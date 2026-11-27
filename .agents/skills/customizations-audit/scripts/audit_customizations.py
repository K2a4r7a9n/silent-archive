#!/opt/homebrew/bin/python3.11
"""
Antigravity Customizations & Spec Freshness Auditor for The Silent Game Archive.

Verifies root .md rules, .agents/skills/*/SKILL.md, .agents/hooks.json + hook scripts,
mcp_server_silent_archive.py live JSON-RPC protocol, ~/.gemini/config/mcp_config.json
registration, and hashes Antigravity's builtin agy-customizations docs to surface
platform updates during weekly audits or interactive reviews.
"""

import argparse
import hashlib
import json
import os
import py_compile
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

PYTHON_BIN = "/opt/homebrew/bin/python3.11"
DEFAULT_BASE_DIR = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..")
)
BUILTIN_AGY_DOCS_DIR = "/Users/karan/.gemini/antigravity/builtin/skills/agy-customizations"
MCP_CONFIG_PATH = os.path.expanduser("~/.gemini/config/mcp_config.json")
VALID_HOOK_EVENTS = {
    "SessionStart",
    "PreToolUse",
    "PostToolUse",
    "PreInvocation",
    "PostInvocation",
    "Stop",
}


def _compute_antigravity_spec_hash(docs_dir: str = BUILTIN_AGY_DOCS_DIR) -> str:
    """Compute a deterministic SHA-256 digest of Antigravity's builtin customization docs."""
    if not os.path.isdir(docs_dir):
        return ""
    h = hashlib.sha256()
    for root, dirs, files in sorted(os.walk(docs_dir)):
        dirs.sort()
        for fn in sorted(files):
            if not fn.endswith(".md"):
                continue
            fp = os.path.join(root, fn)
            rel = os.path.relpath(fp, docs_dir)
            h.update(rel.encode("utf-8"))
            with open(fp, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def _parse_frontmatter(md_text: str) -> Dict[str, str]:
    """Extract simple top-level YAML frontmatter keys (name, description)."""
    if not md_text.startswith("---"):
        return {}
    end_idx = md_text.find("\n---", 3)
    if end_idx == -1:
        return {}
    block = md_text[3:end_idx]
    out: Dict[str, str] = {}
    cur_key = None
    cur_lines: List[str] = []
    for raw_line in block.splitlines():
        if re.match(r"^[a-zA-Z0-9_-]+:", raw_line):
            if cur_key:
                out[cur_key] = " ".join(cur_lines).strip()
            k, v = raw_line.split(":", 1)
            cur_key = k.strip()
            v_clean = v.strip()
            cur_lines = [] if v_clean in (">-", "|", ">", "|-") else [v_clean.strip("'\"")]
        elif cur_key and (raw_line.startswith(" ") or raw_line.startswith("\t")):
            cur_lines.append(raw_line.strip())
    if cur_key:
        out[cur_key] = " ".join(cur_lines).strip()
    return out


def _check_root_markdown_files(base_dir: str, issues: List[str], details: Dict[str, Any]) -> None:
    """Verify root .md rule files exist, obey 24KB limit, and reference real .py files."""
    md_stats: Dict[str, Any] = {}
    for fname in ("AGENTS.md", "GEMINI.md", "CHANNEL_PIPELINE_STANDARDS.md"):
        fpath = os.path.join(base_dir, fname)
        if not os.path.exists(fpath):
            issues.append(f"Missing required root documentation file: {fname}")
            continue
        size_bytes = os.path.getsize(fpath)
        text = open(fpath, "r", encoding="utf-8").read()
        md_stats[fname] = {"bytes": size_bytes}
        if size_bytes >= 24000:
            issues.append(f"{fname} exceeds Antigravity 24,000-byte per-file rule cap ({size_bytes} bytes)")

        # Check backticked script names in root docs exist on disk (excluding placeholder snippets)
        for py_ref in sorted(set(re.findall(r"`([A-Za-z0-9_./-]+\.py)`", text))):
            if py_ref.startswith("<"):
                continue
            cand = os.path.join(base_dir, py_ref)
            if not os.path.exists(cand):
                issues.append(f"{fname} references missing Python file `{py_ref}`")

    std_path = os.path.join(base_dir, "CHANNEL_PIPELINE_STANDARDS.md")
    if os.path.exists(std_path):
        std_txt = open(std_path, "r", encoding="utf-8").read()
        for lock in (
            "## 9. Studio-Grade Growth, Retention & Production Standards",
            "## 10. Antigravity Customizations & Regular Audit Cadence",
        ):
            if lock not in std_txt:
                issues.append(f"CHANNEL_PIPELINE_STANDARDS.md missing '{lock}'")
    subagents_md = os.path.join(base_dir, ".agents", "subagents.md")
    if not os.path.exists(subagents_md):
        issues.append("Missing permanent subagent blueprints file: .agents/subagents.md")
    details["markdown_files"] = md_stats


def _check_skills(base_dir: str, issues: List[str], details: Dict[str, Any]) -> None:
    """Verify .agents/skills/*/SKILL.md frontmatter and local relative links."""
    skills_dir = os.path.join(base_dir, ".agents", "skills")
    if not os.path.isdir(skills_dir):
        issues.append("Missing .agents/skills directory")
        return

    found_skills: List[str] = []
    for entry in sorted(os.listdir(skills_dir)):
        sdir = os.path.join(skills_dir, entry)
        if not os.path.isdir(sdir):
            continue
        skill_md = os.path.join(sdir, "SKILL.md")
        if not os.path.exists(skill_md):
            issues.append(f"Skill '{entry}' missing SKILL.md")
            continue
        found_skills.append(entry)
        content = open(skill_md, "r", encoding="utf-8").read()
        fm = _parse_frontmatter(content)
        if fm.get("name") != entry:
            issues.append(f"Skill '{entry}' SKILL.md frontmatter name ({fm.get('name')!r}) != directory name")
        if not fm.get("description"):
            issues.append(f"Skill '{entry}' SKILL.md missing description in frontmatter")
        for _, rel_target in re.findall(r"\[([^\]]+)\]\((\.[^)]+)\)", content):
            resolved = os.path.normpath(os.path.join(sdir, rel_target))
            if not os.path.exists(resolved):
                issues.append(f"Skill '{entry}' has broken relative link '{rel_target}'")

    for expected in (
        "pipeline-health-audit",
        "safe-pipeline-upgrade",
        "collector-poster-studio",
        "youtube-studio-sync",
        "customizations-audit",
    ):
        if expected not in found_skills:
            issues.append(f"Expected workspace skill '{expected}' not found in .agents/skills/")
    details["skills"] = found_skills


def _extract_hook_script_path(agents_dir: str, cmd: str) -> str:
    """Resolve ./hooks/... script path referenced inside a hooks.json command string."""
    m = re.search(r"(\./hooks/[A-Za-z0-9_.-]+\.py)", cmd)
    if not m:
        return ""
    return os.path.normpath(os.path.join(agents_dir, m.group(1)))


def _dry_run_hook(agents_dir: str, cmd: str, payload: dict) -> Dict[str, Any]:
    """Execute a single hook command with synthetic camelCase stdin payload and parse stdout JSON."""
    script_path = _extract_hook_script_path(agents_dir, cmd)
    py_exe = PYTHON_BIN if os.path.exists(PYTHON_BIN) else sys.executable
    if script_path:
        run_cmd = [py_exe, script_path]
    else:
        run_cmd = ["sh", "-c", cmd]
    proc = subprocess.run(
        run_cmd,
        cwd=agents_dir,
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=5,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Hook exited {proc.returncode}: {proc.stderr.strip()}")
    out_raw = (proc.stdout or "").strip()
    return json.loads(out_raw) if out_raw else {}


def _check_hooks(base_dir: str, issues: List[str], details: Dict[str, Any]) -> None:
    """Validate .agents/hooks.json structure, script compilation, and JSON I/O contract."""
    agents_dir = os.path.join(base_dir, ".agents")
    hooks_json_path = os.path.join(agents_dir, "hooks.json")
    if not os.path.exists(hooks_json_path):
        issues.append("Missing .agents/hooks.json")
        return

    try:
        hooks_cfg = json.load(open(hooks_json_path, "r", encoding="utf-8"))
    except Exception as e:
        issues.append(f"Invalid .agents/hooks.json: {e}")
        return

    checked_scripts: List[str] = []
    for hook_name, cfg in hooks_cfg.items():
        if not isinstance(cfg, dict):
            issues.append(f"Hook '{hook_name}' config must be a JSON object")
            continue
        for ev_key, groups in cfg.items():
            if ev_key == "enabled":
                continue
            if ev_key not in VALID_HOOK_EVENTS:
                issues.append(f"Hook '{hook_name}' uses invalid Antigravity event '{ev_key}'")
                continue
            if not isinstance(groups, list):
                issues.append(f"Hook '{hook_name}.{ev_key}' must be a list")
                continue
            for grp in groups:
                handler_list = grp.get("hooks", []) if ev_key in ("PreToolUse", "PostToolUse") else [grp]
                for h_obj in handler_list:
                    cmd = str(h_obj.get("command") or "")
                    sp = _extract_hook_script_path(agents_dir, cmd)
                    if not sp or not os.path.exists(sp):
                        issues.append(f"Hook '{hook_name}.{ev_key}' references missing script: {cmd}")
                        continue
                    try:
                        py_compile.compile(sp, doraise=True)
                    except Exception as ce:
                        issues.append(f"Hook script failed py_compile ({sp}): {ce}")
                        continue
                    checked_scripts.append(os.path.relpath(sp, base_dir))

                    # Contract smoke test per event type
                    try:
                        if ev_key == "SessionStart":
                            ss_out = _dry_run_hook(
                                agents_dir,
                                cmd,
                                {
                                    "hookEventName": "SessionStart",
                                    "cwd": base_dir,
                                    "workspacePaths": [base_dir],
                                },
                            )
                            steps = ss_out.get("injectSteps")
                            if not isinstance(steps, list) or not steps or not (steps[0].get("systemMessage") or {}).get("systemMessage"):
                                issues.append(f"SessionStart hook did not return valid injectSteps.systemMessage: {ss_out}")
                        elif ev_key == "PreToolUse":
                            allow_out = _dry_run_hook(
                                agents_dir,
                                cmd,
                                {
                                    "hookEventName": "PreToolUse",
                                    "cwd": base_dir,
                                    "toolCall": {"name": "run_command", "args": {"CommandLine": "echo ok"}},
                                },
                            )
                            if allow_out.get("decision") != "allow":
                                issues.append(f"PreToolUse benign dry-run did not allow: {allow_out}")
                            yt_gate_out = _dry_run_hook(
                                agents_dir,
                                cmd,
                                {
                                    "hookEventName": "PreToolUse",
                                    "cwd": base_dir,
                                    "toolCall": {
                                        "name": "run_command",
                                        "args": {"CommandLine": "python3.11 -c 'yt.videos().update(part=\"status\")'"},
                                    },
                                },
                            )
                            if yt_gate_out.get("decision") != "ask":
                                issues.append(f"PreToolUse YouTube live-write gate did not prompt 'ask': {yt_gate_out}")
                            deny_out = _dry_run_hook(
                                agents_dir,
                                cmd,
                                {
                                    "hookEventName": "PreToolUse",
                                    "cwd": base_dir,
                                    "toolCall": {
                                        "name": "edit_file",
                                        "args": {"Path": os.path.join(base_dir, "shorts_renderer.py"), "Replacement": "drawbox"},
                                    },
                                },
                            )
                            if deny_out.get("decision") != "deny":
                                issues.append(f"PreToolUse drawbox guard did not deny: {deny_out}")
                        elif ev_key == "PostToolUse":
                            post_out = _dry_run_hook(
                                agents_dir,
                                cmd,
                                {
                                    "hookEventName": "PostToolUse",
                                    "cwd": base_dir,
                                    "toolCall": {"name": "edit_file", "args": {"Path": os.path.join(base_dir, "AGENTS.md")}},
                                },
                            )
                            if not isinstance(post_out, dict):
                                issues.append(f"PostToolUse hook did not return JSON object: {post_out}")
                        elif ev_key == "Stop":
                            stop_out = _dry_run_hook(
                                agents_dir,
                                cmd,
                                {
                                    "hookEventName": "Stop",
                                    "cwd": base_dir,
                                    "terminationReason": "NO_TOOL_CALL",
                                    "continuationActive": True,
                                },
                            )
                            if stop_out.get("decision") == "continue":
                                issues.append("Stop hook ignored continuationActive=True loop guard")
                    except Exception as he:
                        issues.append(f"Hook '{hook_name}.{ev_key}' contract test error: {he}")

    details["hook_scripts"] = sorted(set(checked_scripts))


def _check_mcp_server(base_dir: str, check_mcp_live: bool, issues: List[str], details: Dict[str, Any]) -> None:
    """Validate mcp_server_silent_archive.py compilation, global registration, and live stdio handshake."""
    mcp_script = os.path.join(base_dir, "mcp_server_silent_archive.py")
    if not os.path.exists(mcp_script):
        issues.append("Missing mcp_server_silent_archive.py")
        return
    try:
        py_compile.compile(mcp_script, doraise=True)
    except Exception as e:
        issues.append(f"mcp_server_silent_archive.py syntax error: {e}")
        return

    if not os.path.exists(MCP_CONFIG_PATH):
        issues.append(f"Missing global Antigravity MCP config: {MCP_CONFIG_PATH}")
    else:
        try:
            mcfg = json.load(open(MCP_CONFIG_PATH, "r", encoding="utf-8"))
            srv = (mcfg.get("mcpServers") or {}).get("silent-archive")
            if not srv:
                issues.append("mcp_config.json missing 'silent-archive' MCP server registration")
            else:
                details["mcp_registration"] = srv
                if srv.get("command") != PYTHON_BIN:
                    issues.append(f"mcp_config.json 'silent-archive' command should be '{PYTHON_BIN}', got {srv.get('command')!r}")
        except Exception as me:
            issues.append(f"Failed parsing {MCP_CONFIG_PATH}: {me}")

    if check_mcp_live:
        py_exe = PYTHON_BIN if os.path.exists(PYTHON_BIN) else sys.executable
        reqs = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
        ]) + "\n"
        try:
            proc = subprocess.run(
                [py_exe, mcp_script],
                cwd=os.path.expanduser("~"),
                input=reqs,
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode != 0:
                issues.append(f"mcp_server_silent_archive.py exited {proc.returncode}: {proc.stderr.strip()}")
                return
            lines = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
            if len(lines) != 2:
                issues.append(f"MCP live stdio expected 2 responses (init + tools/list), got {len(lines)}")
                return
            init_res = lines[0].get("result", {})
            if not init_res.get("protocolVersion") or "tools" not in init_res.get("capabilities", {}):
                issues.append(f"MCP initialize handshake invalid: {init_res}")
            tools_list = (lines[1].get("result") or {}).get("tools", [])
            tool_names = [t.get("name") for t in tools_list]
            details["mcp_tools"] = tool_names
            for req_tool in ("get_daemon_health", "run_invariant_suite", "audit_workspace_customizations"):
                if req_tool not in tool_names:
                    issues.append(f"MCP server missing expected tool '{req_tool}'")
        except Exception as le:
            issues.append(f"MCP live stdio check failed: {le}")


def run_customizations_audit(
    base_dir: str = DEFAULT_BASE_DIR,
    check_mcp_live: bool = True,
    write_report: bool = False,
) -> Dict[str, Any]:
    """Audit all workspace .md docs, skills, hooks, MCP server, and Antigravity spec freshness."""
    issues: List[str] = []
    details: Dict[str, Any] = {}

    _check_root_markdown_files(base_dir, issues, details)
    _check_skills(base_dir, issues, details)
    _check_hooks(base_dir, issues, details)
    _check_mcp_server(base_dir, check_mcp_live, issues, details)

    report_path = os.path.join(base_dir, "logs", "customizations_audit_report.json")
    prev_hash = ""
    if os.path.exists(report_path):
        try:
            prev_data = json.load(open(report_path, "r", encoding="utf-8"))
            prev_hash = str(prev_data.get("last_antigravity_spec_hash") or "")
        except Exception:
            pass

    cur_spec_hash = _compute_antigravity_spec_hash()
    spec_updated = bool(prev_hash and cur_spec_hash and prev_hash != cur_spec_hash)

    result = {
        "passed": len(issues) == 0,
        "issues": issues,
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "antigravity_spec_hash": cur_spec_hash,
        "last_antigravity_spec_hash": cur_spec_hash or prev_hash,
        "antigravity_spec_updated": spec_updated,
        "details": details,
    }

    if write_report:
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        tmp_p = f"{report_path}.tmp.{os.getpid()}"
        with open(tmp_p, "w", encoding="utf-8") as rf:
            json.dump(result, rf, indent=2)
        os.replace(tmp_p, report_path)

    return result


def run_weekly_customizations_audit_if_due(
    base_dir: str = DEFAULT_BASE_DIR,
    min_interval_hours: float = 168.0,
    force: bool = False,
) -> Dict[str, Any]:
    """Run customization + Antigravity spec freshness audit at most once per interval (default 7d)."""
    report_path = os.path.join(base_dir, "logs", "customizations_audit_report.json")
    if not force and os.path.exists(report_path):
        age_hours = (time.time() - os.path.getmtime(report_path)) / 3600.0
        if age_hours < float(min_interval_hours):
            return {"status": "fresh_skip", "age_hours": round(age_hours, 1), "passed": True}

    res = run_customizations_audit(base_dir=base_dir, check_mcp_live=True, write_report=True)
    res["status"] = "updated"
    return res


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Audit Antigravity workspace customizations & spec freshness.")
    parser.add_argument("--force", action="store_true", help="Force audit and write logs/customizations_audit_report.json")
    parser.add_argument("--no-mcp-live", action="store_true", help="Skip spawning mcp_server_silent_archive.py")
    args = parser.parse_args()

    out = run_customizations_audit(check_mcp_live=not args.no_mcp_live, write_report=args.force)
    print(json.dumps(out, indent=2))
    sys.exit(0 if out["passed"] else 1)
