"""A bad DISPLAY_TIMEZONE is a plain refusal at startup: one line, no traceback."""
import os
import subprocess
import sys

import pytest

from app.alerts import Alerts
from app.main import create_app


def test_create_app_refuses_a_bad_zone_with_the_reason(monkeypatch):
    monkeypatch.setenv("DISPLAY_TIMEZONE", "Mars/Base")
    with pytest.raises(SystemExit) as exc:
        create_app(alerts=Alerts())
    message = str(exc.value.code)
    assert message.startswith("Santa did not start:")
    assert "DISPLAY_TIMEZONE must be an IANA timezone name" in message
    assert "Mars/Base" not in message


def test_the_server_command_prints_the_reason_and_no_traceback():
    env = {k: v for k, v in os.environ.items() if not k.startswith("TG_LOG_")}
    env["DISPLAY_TIMEZONE"] = "Mars/Base"
    run = subprocess.run(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--port", "0"],
        env=env, capture_output=True, text=True, timeout=30,
    )
    assert run.returncode != 0
    assert "Santa did not start: DISPLAY_TIMEZONE must be an IANA timezone name" in run.stderr
    assert "Traceback" not in run.stderr and "Traceback" not in run.stdout
