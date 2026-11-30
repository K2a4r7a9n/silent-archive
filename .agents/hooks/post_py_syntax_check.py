#!/opt/homebrew/bin/python3.11
"""
PostToolUse Python syntax verifier for The Silent Game Archive.
Runs py_compile after edit_file/write_file on any .py file and logs errors to logs/hook_alerts.log.
"""

import json
import os
import py_compile
import subprocess
import sys
from datetime import datetime, timezone


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print("{}")
        return

    args = (payload.get("toolCall") or {}).get("args") or {}
    path = str(args.get("Path") or "")
    if path.endswith(".py") and os.path.exists(path):
        cwd = str(payload.get("cwd") or os.getcwd())
        alert_log = os.path.join(cwd, "logs", "hook_alerts.log")
        try:
            py_compile.compile(path, doraise=True)
        except Exception as exc:
            try:
                os.makedirs(os.path.dirname(alert_log), exist_ok=True)
                with open(alert_log, "a", encoding="utf-8") as af:
                    af.write(f"[{datetime.now(timezone.utc).isoformat()}] py_compile error in {path}: {exc}\n")
            except Exception:
                pass
        contract_script = os.path.join(cwd, "scripts", "check_module_contracts.py")
        if os.path.exists(contract_script) and os.path.dirname(os.path.abspath(path)) == os.path.abspath(cwd):
            try:
                chk = subprocess.run(
                    [sys.executable, contract_script, "--file", path],
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if chk.returncode != 0:
                    os.makedirs(os.path.dirname(alert_log), exist_ok=True)
                    with open(alert_log, "a", encoding="utf-8") as af:
                        af.write(f"[{datetime.now(timezone.utc).isoformat()}] contract error in {path}: {(chk.stderr or chk.stdout).strip()}\n")
            except Exception:
                pass

    print("{}")


if __name__ == "__main__":
    main()
