"""The deploy scripts, run for real against a fake `docker` and a real git repo.

What matters: only the `santa` container is ever touched, a bad deploy is loud and
tells you how to go back, the CI key can run nothing but "deploy <sha>", and old or
foreign commits are refused.
"""
import os
import re
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REMOTE = ROOT / "deploy" / "remote-deploy.sh"
ENTRY = ROOT / "deploy" / "server-entry.sh"
SHA = "a" * 40

FAKE_DOCKER = textwrap.dedent(r"""
    #!/usr/bin/env bash
    # records every call; health states are popped from $FAKE_DIR/health (last one repeats)
    echo "docker $*" >> "$FAKE_DIR/log"
    case "$1" in
      inspect)
        f="$FAKE_DIR/health"
        state=$(head -n1 "$f")
        if [ "$(wc -l < "$f")" -gt 1 ]; then tail -n +2 "$f" > "$f.tmp" && mv "$f.tmp" "$f"; fi
        [ "$state" = none ] && exit 1
        echo "$state" ;;
      image)  [ -f "$FAKE_DIR/has_image" ] || exit 1 ;;
      logs)   echo "fake log line one"; echo "fake log line two" ;;
      exec)   [ -f "$FAKE_DIR/exec_fails" ] && exit 1; echo '{"status":"ok"}' ;;
      compose)
        case "$*" in
          *"build santa"*) if [ -f "$FAKE_DIR/build_fails" ]; then exit 1; fi ;;
          *"up -d"*)       if [ -f "$FAKE_DIR/up_fails" ]; then exit 1; fi ;;
        esac ;;
      *)      : ;;
    esac
""").lstrip()


@pytest.fixture()
def env(tmp_path):
    fake = tmp_path / "fake"
    bin_dir = tmp_path / "bin"
    app = tmp_path / "app"
    for d in (fake, bin_dir, app):
        d.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
    (app / ".env").write_text("SESSION_SECRET=TOP-SECRET-VALUE\n")
    (fake / "log").write_text("")
    (fake / "health").write_text("healthy\nstarting\nhealthy\n")
    e = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", FAKE_DIR=str(fake), SANTA_DIR=str(app),
             SANTA_POLL_SECONDS="0", SANTA_HEALTH_TIMEOUT="5", SECRET_IN_ENV="TOP-SECRET-VALUE")
    return e, fake, app


def run_remote(env_tuple, sha=SHA):
    e, fake, app = env_tuple
    r = subprocess.run(["bash", str(REMOTE), sha], env=e, capture_output=True, text=True, timeout=30)
    calls = (fake / "log").read_text().splitlines()
    return r, calls


FORBIDDEN = ("restart", " rm ", " stop", "kill", " down", "prune", "network", "volume", "system",
             "--remove-orphans", " -v", "pause", "update")


def test_a_good_deploy_touches_only_the_santa_container(env):
    r, calls = run_remote(env)
    assert r.returncode == 0, r.stderr
    joined = "\n".join(calls)
    compose = "docker compose -f docker-compose.yml -f docker-compose.heylark.yml"
    assert f"{compose} build santa" in calls
    assert f"{compose} up -d --force-recreate --no-deps santa" in calls
    for word in FORBIDDEN:
        assert word not in joined, f"deploy used {word!r}:\n{joined}"
    # every inspect/logs/exec/ps targets santa and nothing else
    for call in calls:
        if call.startswith(("docker inspect", "docker logs", "docker exec")):
            assert call.split()[2] == "santa", call
    assert "DEPLOY OK" in r.stdout and "before: 'santa' is healthy" in r.stdout


def test_it_checks_health_before_and_after_and_probes_the_endpoint(env):
    r, calls = run_remote(env)
    inspects = [c for c in calls if c.startswith("docker inspect")]
    assert len(inspects) >= 2                                    # before, then waiting
    assert any(c.startswith("docker exec santa python -c") and "/health" in c for c in calls)
    assert calls.index(next(c for c in calls if c.startswith("docker inspect"))) < calls.index(
        next(c for c in calls if "up -d" in c))                  # the "before" look comes first


def test_the_known_good_image_is_kept_for_rollback_and_each_build_is_tagged(env):
    e, fake, _ = env
    (fake / "has_image").write_text("")
    r, calls = run_remote(env)
    assert "docker tag secret-santa:local secret-santa:previous" in calls
    assert f"docker tag secret-santa:local secret-santa:{SHA[:12]}" in calls
    assert calls.index("docker tag secret-santa:local secret-santa:previous") < next(
        i for i, c in enumerate(calls) if c.endswith("build santa"))        # before the new build overwrites it


def test_a_broken_current_container_does_not_overwrite_the_rollback_image(env):
    e, fake, _ = env
    (fake / "has_image").write_text("")
    (fake / "health").write_text("unhealthy\nhealthy\n")
    r, calls = run_remote(env)
    assert r.returncode == 0
    assert "docker tag secret-santa:local secret-santa:previous" not in calls
    assert "WARNING 'santa' is unhealthy" in r.stdout


def test_first_deploy_has_no_previous_image_and_still_works(env):
    e, fake, _ = env
    (fake / "health").write_text("none\nstarting\nhealthy\n")
    r, calls = run_remote(env)
    assert r.returncode == 0 and "not running (first deploy?)" in r.stdout
    assert not any(c.endswith("secret-santa:previous") for c in calls)


def test_unhealthy_after_deploy_is_red_with_logs_and_the_way_back(env):
    e, fake, _ = env
    (fake / "health").write_text("healthy\nstarting\nunhealthy\n")
    r, calls = run_remote(env)
    assert r.returncode == 1
    assert "DEPLOY FAILED" in r.stderr and "unhealthy" in r.stderr
    assert "fake log line two" in r.stderr                       # the last log lines are shown
    assert "docker tag secret-santa:previous secret-santa:local" in r.stderr
    assert "up -d --force-recreate --no-deps --no-build santa" in r.stderr
    assert "DEPLOY OK" not in r.stdout


def test_never_becoming_healthy_times_out_red(env):
    e, fake, _ = env
    e["SANTA_HEALTH_TIMEOUT"] = "1"
    e["SANTA_POLL_SECONDS"] = "0.2"
    (fake / "health").write_text("healthy\nstarting\n")
    r, _ = run_remote(env)
    assert r.returncode == 1
    assert "did not become healthy within 1s" in r.stderr and "state: starting" in r.stderr


def test_docker_healthy_but_health_endpoint_not_ok_is_still_red(env):
    e, fake, _ = env
    (fake / "exec_fails").write_text("")
    r, _ = run_remote(env)
    assert r.returncode == 1 and "/health did not answer ok" in r.stderr


def test_no_env_file_stops_before_touching_docker(env):
    e, fake, app = env
    (app / ".env").unlink()
    r, calls = run_remote(env)
    assert r.returncode == 1 and "no .env" in r.stderr
    assert calls == []


def test_secrets_never_reach_the_output(env):
    r, calls = run_remote(env)
    assert "TOP-SECRET-VALUE" not in r.stdout + r.stderr + "\n".join(calls)


def test_scripts_never_trace_commands():
    for script in (REMOTE, ENTRY):
        code = "\n".join(l for l in script.read_text().splitlines() if not l.lstrip().startswith("#"))
        assert not re.search(r"\bset\s+-[a-zA-Z]*x", code), "command tracing would print secrets"
        assert "xtrace" not in code and "StrictHostKeyChecking=no" not in code


# --- the entry point for the CI key -----------------------------------------------------

def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=ci", "-c", "user.email=ci@example.test", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def server(tmp_path):
    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    srv = tmp_path / "server"
    git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", str(origin), str(work))
    (work / "deploy").mkdir()
    shas = []
    for n in (1, 2, 3):
        (work / "deploy" / "remote-deploy.sh").write_text(f'#!/usr/bin/env bash\necho "REMOTE-DEPLOY-RAN $1 v{n}"\n')
        git(work, "add", "-A")
        git(work, "commit", "-m", f"c{n}")
        shas.append(git(work, "rev-parse", "HEAD"))
    git(work, "push", "origin", "HEAD:main")
    git(work, "checkout", "-b", "feature", shas[0])
    (work / "x.txt").write_text("not on main")
    git(work, "add", "-A")
    git(work, "commit", "-m", "side")
    side = git(work, "rev-parse", "HEAD")
    git(work, "push", "origin", "feature")
    git(tmp_path, "clone", str(origin), str(srv))
    git(srv, "checkout", "--detach", shas[0])
    return srv, shas, side


def run_entry(srv, request):
    e = dict(os.environ, SANTA_DIR=str(srv))
    if request is not None:
        e["SSH_ORIGINAL_COMMAND"] = request
    else:
        e.pop("SSH_ORIGINAL_COMMAND", None)
    return subprocess.run(["bash", str(ENTRY)], env=e, capture_output=True, text=True, timeout=30)


def test_the_key_can_deploy_a_commit_that_is_on_main(server):
    srv, (c1, c2, c3), _ = server
    r = run_entry(srv, f"deploy {c3}")
    assert r.returncode == 0, r.stderr
    assert f"REMOTE-DEPLOY-RAN {c3} v3" in r.stdout          # it ran the script FROM that commit
    assert git(srv, "rev-parse", "HEAD") == c3


def test_redeploying_the_same_commit_is_fine(server):
    srv, (c1, *_), _ = server
    assert run_entry(srv, f"deploy {c1}").returncode == 0


@pytest.mark.parametrize("request_text", [
    None, "", "ls", "bash", "deploy", "deploy main", "deploy abc", "deploy " + "A" * 40,
    "deploy " + "a" * 39, "deploy " + "a" * 41, "deploy " + "a" * 40 + "; rm -rf /",
    "deploy " + "a" * 40 + " extra", "  deploy " + "a" * 40, "deploy $(id)", "scp -t /tmp",
    "deploy " + "a" * 40 + "\nid",
])
def test_anything_but_deploy_and_a_sha_is_refused_without_touching_the_repo(server, request_text):
    srv, (c1, *_), _ = server
    r = run_entry(srv, request_text)
    assert r.returncode == 2 and "may only run 'deploy <40-hex commit sha>'" in r.stderr
    assert git(srv, "rev-parse", "HEAD") == c1
    assert "REMOTE-DEPLOY-RAN" not in r.stdout


def test_a_commit_that_is_not_on_main_is_refused(server):
    srv, (c1, *_), side = server
    r = run_entry(srv, f"deploy {side}")
    assert r.returncode == 1 and "is not" in r.stderr
    assert git(srv, "rev-parse", "HEAD") == c1


def test_a_commit_that_does_not_exist_is_refused(server):
    srv, (c1, *_), _ = server
    r = run_entry(srv, "deploy " + "1" * 40)
    assert r.returncode == 1
    assert git(srv, "rev-parse", "HEAD") == c1


def test_going_back_to_an_older_commit_is_refused_here(server):
    srv, (c1, c2, c3), _ = server
    assert run_entry(srv, f"deploy {c3}").returncode == 0
    r = run_entry(srv, f"deploy {c2}")
    assert r.returncode == 1 and "older than the deployed" in r.stderr and "docs/DEPLOY.md" in r.stderr
    assert git(srv, "rev-parse", "HEAD") == c3


# --- the message to the ops chat -------------------------------------------------------------
# The whole deploy, for real: the entry script, a real git origin, the REAL remote-deploy.sh,
# a fake `docker` and a fake `curl` that records what it was asked to send.

FAKE_CURL = textwrap.dedent(r"""
    #!/usr/bin/env bash
    n=$(( $(ls "$FAKE_DIR"/curl_args_* 2>/dev/null | wc -l) + 1 ))
    printf '%s\0' "$@" > "$FAKE_DIR/curl_args_$n"      # NUL-separated: a message can have several lines
    cat > "$FAKE_DIR/curl_stdin_$n"
    [ -f "$FAKE_DIR/curl_exit" ] && exit "$(cat "$FAKE_DIR/curl_exit")"
    exit 0
""").lstrip()

TOKEN = "123456:OPS-TOKEN-abc_DEF"
OPS = f"TG_LOG_BOT_TOKEN={TOKEN}\nTG_LOG_CHAT_ID=-1001234567890\nTG_LOG_THREAD_SANTA=42\n"
# the ops-group template: "<emoji> <b>🎅 santa</b> <word>", a detail line, parse_mode HTML
SUCCESS = re.compile(r"^✅ <b>🎅 santa</b> deployed\n.+\n<code>[0-9a-f]{7}</code>\nhealthy$")
FAILURE = re.compile(r"^❌ <b>🎅 santa</b> deploy failed\nшаг: (pull|build|recreate|healthcheck) · <code>[0-9a-f]{7}</code>$")


@pytest.fixture()
def full(tmp_path):
    origin, work, srv = tmp_path / "origin.git", tmp_path / "work", tmp_path / "server"
    fake, bin_dir = tmp_path / "fake", tmp_path / "bin"
    fake.mkdir()
    bin_dir.mkdir()
    for name, body in (("docker", FAKE_DOCKER), ("curl", FAKE_CURL)):
        f = bin_dir / name
        f.write_text(body)
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", str(origin), str(work))
    (work / "deploy").mkdir()
    (work / "deploy" / "remote-deploy.sh").write_text(REMOTE.read_text())
    git(work, "add", "-A")
    git(work, "commit", "-m", "c1")
    sha = git(work, "rev-parse", "HEAD")
    git(work, "push", "origin", "HEAD:main")
    git(tmp_path, "clone", str(origin), str(srv))
    (srv / ".env").write_text("SESSION_SECRET=TOP-SECRET-VALUE\n" + OPS)
    (fake / "log").write_text("")
    (fake / "health").write_text("healthy\nstarting\nhealthy\n")
    e = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", FAKE_DIR=str(fake), SANTA_DIR=str(srv),
             SANTA_POLL_SECONDS="0", SANTA_HEALTH_TIMEOUT="3", SSH_ORIGINAL_COMMAND=f"deploy {sha}")
    return e, fake, srv, sha, work


def deploy(f):
    e, *_ = f
    return subprocess.run(["bash", str(ENTRY)], env=e, capture_output=True, text=True, timeout=60)


def sent(fake):
    """Every message curl was asked to send: (args, stdin, text)."""
    out = []
    for args_file in sorted(fake.glob("curl_args_*")):
        args = args_file.read_text().split("\0")[:-1]
        stdin = (fake / args_file.name.replace("args", "stdin")).read_text()
        text = next(a[len("text="):] for a in args if a.startswith("text="))
        out.append((args, stdin, text))
    return out


def test_a_good_deploy_says_so_with_only_the_short_sha(full):
    e, fake, srv, sha, _ = full
    r = deploy(full)
    assert r.returncode == 0, r.stderr
    [(args, stdin, text)] = sent(fake)
    assert SUCCESS.match(text) and text == f"✅ <b>🎅 santa</b> deployed\nc1\n<code>{sha[:7]}</code>\nhealthy"
    assert "chat_id=-1001234567890" in args and "message_thread_id=42" in args
    assert "parse_mode=HTML" in args and "disable_notification=true" in args        # HTML, and no sound
    assert "--max-time" in args and args[args.index("--max-time") + 1] == "10"


def test_the_token_is_only_ever_on_curls_stdin(full):
    e, fake, *_ = full
    r = deploy(full)
    [(args, stdin, text)] = sent(fake)
    assert TOKEN in stdin and "api.telegram.org/bot" in stdin
    assert TOKEN not in "\n".join(args) and TOKEN not in text
    assert TOKEN not in r.stdout + r.stderr + (fake / "log").read_text()
    assert "TOP-SECRET-VALUE" not in r.stdout + r.stderr


@pytest.mark.parametrize("env_text", [
    "SESSION_SECRET=x\n",                                              # nothing set
    f"TG_LOG_BOT_TOKEN={TOKEN}\n",                                     # no chat
    "TG_LOG_CHAT_ID=-100\n",                                           # no token
    f"TG_LOG_BOT_TOKEN={TOKEN}\nTG_LOG_CHAT_ID=\n",                    # empty chat
    'TG_LOG_BOT_TOKEN=12:ab" url="http://evil.test\nTG_LOG_CHAT_ID=-100\n',   # not a token: never reaches curl
    f"TG_LOG_BOT_TOKEN={TOKEN}\nTG_LOG_CHAT_ID=abc\n",                 # not a chat id
])
def test_without_usable_settings_the_deploy_is_silent_and_unaffected(full, env_text):
    e, fake, srv, *_ = full
    (srv / ".env").write_text(env_text)
    r = deploy(full)
    assert r.returncode == 0, r.stderr
    assert sent(fake) == []
    assert "DEPLOY OK" in r.stdout


def test_a_missing_env_file_is_silent_too(full):
    e, fake, srv, *_ = full
    (srv / ".env").unlink()
    r = deploy(full)
    assert r.returncode == 1 and "no .env" in r.stderr             # the deploy itself refuses, as before
    assert all(FAILURE.match(t) for *_, t in sent(fake))


def test_the_topic_is_optional_and_must_be_a_number(full):
    e, fake, srv, *_ = full
    for thread in ("", "TG_LOG_THREAD_SANTA=abc\n"):
        for old in fake.glob("curl_*"):
            old.unlink()
        (srv / ".env").write_text(f"TG_LOG_BOT_TOKEN={TOKEN}\nTG_LOG_CHAT_ID=-1001\n{thread}")
        assert deploy(full).returncode == 0
        [(args, *_)] = sent(fake)
        assert not any(a.startswith("message_thread_id") for a in args)


def test_the_env_file_is_read_not_run_and_quotes_and_windows_line_ends_are_handled(full):
    e, fake, srv, *_ = full
    (srv / ".env").write_text(
        'EVIL=$(touch PWNED)\r\nTG_LOG_BOT_TOKEN="%s"\r\nTG_LOG_CHAT_ID=\'-1001\'\r\nTG_LOG_THREAD_SANTA=7\r\n' % TOKEN)
    assert deploy(full).returncode == 0
    assert not (srv / "PWNED").exists() and not (Path.cwd() / "PWNED").exists()
    [(args, stdin, _)] = sent(fake)
    assert TOKEN in stdin and "chat_id=-1001" in args and "message_thread_id=7" in args


@pytest.mark.parametrize("marker,step", [("build_fails", "build"), ("up_fails", "recreate")])
def test_a_failed_step_is_reported_by_name_and_the_exit_code_stays(full, marker, step):
    e, fake, srv, sha, _ = full
    (fake / marker).write_text("")
    r = deploy(full)
    assert r.returncode == 1                                      # unchanged by the message
    [(args, stdin, text)] = sent(fake)
    assert text == f"❌ <b>🎅 santa</b> deploy failed\nшаг: {step} · <code>{sha[:7]}</code>"
    assert FAILURE.match(text) and "disable_notification=true" not in args           # a failure makes a sound
    assert "DEPLOY OK" not in r.stdout


def test_an_unhealthy_container_is_reported_as_the_healthcheck_step(full):
    e, fake, srv, sha, _ = full
    (fake / "health").write_text("healthy\nstarting\nunhealthy\n")
    r = deploy(full)
    assert r.returncode == 1
    [(*_, text)] = sent(fake)
    assert text == f"❌ <b>🎅 santa</b> deploy failed\nшаг: healthcheck · <code>{sha[:7]}</code>"
    assert "fake log line two" in r.stderr                        # the red build still shows the log


def test_a_failed_git_step_is_reported_as_pull(full):
    e, fake, srv, sha, _ = full
    git(srv, "remote", "set-url", "origin", str(srv / "does-not-exist"))
    r = deploy(full)
    assert r.returncode != 0
    [(*_, text)] = sent(fake)
    assert text == f"❌ <b>🎅 santa</b> deploy failed\nшаг: pull · <code>{sha[:7]}</code>"


def test_a_refusal_is_not_a_failed_deploy_and_says_nothing(full):
    e, fake, srv, sha, work = full
    e["SSH_ORIGINAL_COMMAND"] = "deploy " + "1" * 40
    assert deploy(full).returncode == 1
    e["SSH_ORIGINAL_COMMAND"] = "ls"
    assert deploy(full).returncode == 2
    assert sent(fake) == []


@pytest.mark.parametrize("code", ["7", "28", "22"])
def test_a_failing_curl_changes_nothing(full, code):
    e, fake, *_ = full
    (fake / "curl_exit").write_text(code)
    r = deploy(full)
    assert r.returncode == 0 and "DEPLOY OK" in r.stdout
    (fake / "build_fails").write_text("")
    assert deploy(full).returncode == 1                           # and a red deploy stays red with the exit code it had


def test_every_message_is_one_of_two_sentences(full):
    """The text carries a short sha, a status and a step name: nothing else."""
    e, fake, srv, sha, _ = full
    deploy(full)
    for marker in ("build_fails", "up_fails"):
        (fake / marker).write_text("")
        deploy(full)
        (fake / marker).unlink()
    texts = [t for *_, t in sent(fake)]
    assert len(texts) == 3
    assert SUCCESS.match(texts[0]) and all(FAILURE.match(t) for t in texts[1:])
    for t in texts:
        assert sha not in t and "TOP-SECRET" not in t and TOKEN not in t and "-1001234567890" not in t


def test_the_scripts_parse_and_never_source_the_env_file_or_run_curl_loudly():
    for script in (REMOTE, ENTRY):
        assert subprocess.run(["bash", "-n", str(script)]).returncode == 0
    code = "\n".join(l for l in ENTRY.read_text().splitlines() if not l.lstrip().startswith("#"))
    assert not re.search(r"(^|\s)(source|\.)\s+\S*\.env", code)
    assert not re.search(r"\bcurl\b[^\n]*\s-[a-zA-Z]*v", code) and "--verbose" not in code and "--trace" not in code
    assert "--max-time 10" in code and ">/dev/null 2>&1 || true" in code
    # the forced command is still "deploy <40-hex sha>" and nothing else
    assert "^deploy ([0-9a-f]{40})$" in code
