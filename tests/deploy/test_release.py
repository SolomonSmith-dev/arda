from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not shutil.which("flock"), reason="Linux release host")
def test_release_keeps_previous_image_and_offers_rollback(tmp_path):
    # Pretend both images already exist. Record exactly which one Compose starts.
    docker = tmp_path / "docker"
    docker.write_text("""#!/bin/sh
case "$*" in
  *"ps -q api") echo active ;;
  *"State.Health.Status"*) echo healthy ;;
  *"{{.Image}}"*) echo sha256:old ;;
  *"{{.Id}}"*) echo sha256:new ;;
  "tag "*) echo "$*" >>"$CALLS" ;;
  *"up -d"*) echo "$ARDA_DEMO_IMAGE" >>"$CALLS"; exit "${FAIL_HEALTH:-0}" ;;
esac
""")
    docker.chmod(0o700)
    calls = tmp_path / "calls"
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "CALLS": str(calls)}
    # Use a scratch repo so parallel tests and actual releases cannot share a lock.
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "test"],
                   cwd=tmp_path, check=True)
    script = ["bash", str(ROOT / "deploy/demo/release.sh")]
    failed = subprocess.run([*script, "deploy", "HEAD"], env={**env, "FAIL_HEALTH": "1"},
                            cwd=tmp_path, capture_output=True, text=True)
    assert failed.returncode != 0 and "release.sh rollback" in failed.stderr
    subprocess.run([*script, "rollback"], env=env, cwd=tmp_path, check=True)
    commands = calls.read_text().splitlines()
    assert commands[0] == "tag sha256:old arda-demo:previous"
    assert commands[-1] == "arda-demo:previous"
