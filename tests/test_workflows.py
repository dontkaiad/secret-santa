"""Guards on the CI/CD files, so a careless edit cannot quietly weaken them."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = {p.stem: p for p in (ROOT / ".github" / "workflows").glob("*.yml")}
TEXT = {name: p.read_text() for name, p in WORKFLOWS.items()}
DOC = {name: yaml.safe_load(t) for name, t in TEXT.items()}


def on(doc):
    return doc.get("on") or doc.get(True)          # PyYAML reads the key `on` as boolean True


def test_both_workflows_exist():
    assert set(WORKFLOWS) == {"test", "deploy"}


@pytest.mark.parametrize("name", sorted(WORKFLOWS))
def test_every_action_is_pinned_to_a_commit_sha(name):
    uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", TEXT[name], re.M)
    for ref in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", ref), f"{name}: {ref} is not pinned by SHA"


@pytest.mark.parametrize("name", sorted(WORKFLOWS))
def test_the_token_is_read_only_by_default(name):
    assert DOC[name]["permissions"] == {"contents": "read"}
    for job in DOC[name]["jobs"].values():
        assert "permissions" not in job, "jobs must not widen the token"


@pytest.mark.parametrize("name", sorted(WORKFLOWS))
def test_no_dangerous_triggers_or_shell_habits(name):
    text = TEXT[name]
    assert "pull_request_target" not in text
    assert "StrictHostKeyChecking=no" not in text and "StrictHostKeyChecking no" not in text
    assert not re.search(r"^\s*set\s+-[a-zA-Z]*x", text, re.M) and "xtrace" not in text
    assert "persist-credentials: false" in text or name == "deploy"
    # no addresses or hosts of the real server are written into the repo
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text)


def test_tests_run_python_312_postgres_16_and_forbid_skips():
    t = TEXT["test"]
    assert 'python-version: "3.12"' in t and "image: postgres:16" in t
    assert "TEST_DATABASE_URL" in t and "--timeout=" in t and "--session-timeout=" in t
    assert "scripts/ci_no_skips.py" in t
    assert "fetch-depth: 0" in t and "gitleaks" in t and "--exit-code 1" in t       # whole history
    assert "docker build" in t and "ci_check_image.sh" in t and "push" not in t.split("docker build")[1].split("\n")[0]
    assert "npm ci" in t and "npm test" in t and "npm run build" in t


def test_gitleaks_download_is_checksum_verified():
    t = TEXT["test"]
    assert re.search(r"[0-9a-f]{64}\s+gitleaks\.tgz", t) and "sha256sum -c" in t
    assert re.search(r"releases/download/v\d+\.\d+\.\d+/", t)                      # an exact version, not latest


def test_deploy_runs_only_after_green_tests_on_main():
    d = DOC["deploy"]
    assert on(d) == {"workflow_run": {"workflows": ["Tests"], "types": ["completed"], "branches": ["main"]}}
    cond = d["jobs"]["deploy"]["if"]
    for part in ("conclusion == 'success'", "event == 'push'", "head_branch == 'main'"):
        assert part in cond


def test_deploys_never_overlap_and_are_never_cancelled_midway():
    c = DOC["deploy"]["concurrency"]
    assert c["group"] == "deploy-santa" and c["cancel-in-progress"] is False


def test_deploy_uses_only_the_documented_secrets_and_pins_the_host_key():
    t = TEXT["deploy"]
    assert set(re.findall(r"secrets\.(\w+)", t)) == {
        "SERVER_HOST", "SERVER_USER", "SSH_PRIVATE_KEY", "SERVER_HOST_KEY",
        "TG_LOG_BOT_TOKEN", "TG_LOG_CHAT_ID"}             # the last two: only the red-tests notice, see below
    # Only the port is a plain variable. A variable is printed in the Actions log; the host key is not.
    assert set(re.findall(r"vars\.(\w+)", t)) == {"SERVER_PORT"}
    assert "StrictHostKeyChecking=yes" in t and "UserKnownHostsFile" in t and "IdentitiesOnly=yes" in t
    assert 'rm -f ~/.ssh/deploy_key' in t and "if: always()" in t


def test_deploy_sends_only_the_deploy_command_with_the_tested_sha():
    t = TEXT["deploy"]
    assert '"deploy ${SHA}"' in t and "workflow_run.head_sha" in t
    assert "${{ secrets" not in re.sub(r"^\s+[\w-]+:\s*\$\{\{ secrets\.\w+ \}\}\s*$", "", t, flags=re.M), \
        "secrets must only be passed through env:, never expanded inside scripts"


def test_pre_commit_and_ci_share_one_gitleaks_config():
    assert "gitleaks" in (ROOT / ".pre-commit-config.yaml").read_text()
    assert "--config .gitleaks.toml" in (ROOT / ".pre-commit-config.yaml").read_text()
    assert "useDefault = true" in (ROOT / ".gitleaks.toml").read_text()


def test_a_red_suite_is_reported_through_the_pinned_ops_action_and_nothing_else_is_double_reported():
    d = DOC["deploy"]
    job = d["jobs"]["notify-tests-failed"]
    cond = job["if"]
    assert "conclusion == 'failure'" in cond and "event == 'push'" in cond and "head_branch == 'main'" in cond
    [step] = job["steps"]
    assert re.fullmatch(r"dontkaiad/ops-notify@[0-9a-f]{40}", step["uses"])
    assert step["with"]["project"] == "santa" and step["with"]["kind"] == "deploy_fail"
    # how a deploy itself went is told by the server (deploy/server-entry.sh): no second message from CI
    deploy_steps = " ".join(str(st) for st in d["jobs"]["deploy"]["steps"])
    assert "ops-notify" not in deploy_steps
