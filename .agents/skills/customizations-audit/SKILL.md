---
name: customizations-audit
description: >-
  Audits workspace .md rules, .agents/skills/, .agents/hooks.json lifecycle hooks,
  mcp_server_silent_archive.py live stdio protocol, and builtin Antigravity customization
  spec changes. Use on a regular schedule or after Antigravity updates to prevent drift.
---

# Antigravity Customizations & Spec Freshness Audit

Keeps [AGENTS.md](../../../AGENTS.md), [GEMINI.md](../../../GEMINI.md), [CHANNEL_PIPELINE_STANDARDS.md](../../../CHANNEL_PIPELINE_STANDARDS.md), workspace skills, lifecycle hooks, and the `silent-archive` MCP server aligned with both our evolving codebase and Antigravity platform updates.

## Automated & On-Demand Execution

Run the auditor script [audit_customizations.py](./scripts/audit_customizations.py):

```bash
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
python3.11 .agents/skills/customizations-audit/scripts/audit_customizations.py --force
```

## What It Verifies

1. **Root `.md` Integrity & Size Budgets**: All rule files exist, remain well below Antigravity's `24,000`-byte per-file rule cap, retain Sections 9 & 10, contain zero forbidden terms (`walkthrough`), and reference only existing `.py` modules on disk.
2. **Skills Discovery & Links**: Every `.agents/skills/*/SKILL.md` has valid YAML frontmatter (`name` matching folder name, non-empty `description`) and valid relative links.
3. **Lifecycle Hooks Contract**: `.agents/hooks.json` uses valid Antigravity lifecycle events (`SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation`, `Stop`), all hook scripts compile, and each passes a live camelCase JSON `stdin` -> `stdout` contract dry run.
4. **Custom MCP Server & Global Registration**: `mcp_server_silent_archive.py` compiles, passes live `initialize` + `tools/list` over stdio, and `"silent-archive"` is registered in `~/.gemini/config/mcp_config.json` with `/opt/homebrew/bin/python3.11`.
5. **Antigravity Spec Freshness**: Hashes Antigravity's builtin `agy-customizations` docs and flags `antigravity_spec_updated: true` in `logs/customizations_audit_report.json` whenever a platform update modifies hook/rule/skill/MCP contracts.
