# LgcY Agent Harness Skill Pack (v1)

Real production files and protocols distilled from running Claude, Codex, and Gemini side by side on Windows 11.

## Measured Wins Inside This Pack
- **10.5x faster Windows shell execution:** 824ms cold Git Bash -> 78ms warm persistent hidden shell -> 1.2ms in-process built-ins
- **1/36 -> 11/12 visual bug detection:** 8x nearest-neighbor hard-pixel crops at 100% and 125% DPI with zero false alarms
- **Zero-plaintext credential isolation:** Single-file stdlib Python Win32 DPAPI vault (`CryptProtectData`) so LLMs never touch raw API keys
- **-51% to -59% token burn:** medium vs xhigh replay benchmarking + fresh blind readers catching defects in 4/4 patches in 2.92 min

## Contents
1. `01-win32-dpapi-agent-vault.py` — Standalone stdlib Windows DPAPI encrypted secret vault (`set`, `list`, `delete`, `exec`)
2. `02-perspective-handoff-and-token-roi.md` — Drop into any `AGENTS.md` or `SKILL.md`
3. `03-8x-pixel-crop-ui-qa-protocol.md` + `03-8x-pixel-crop-ui-qa.py` — Deterministic optical QA protocol and runnable 8x crop / settle-diff / blind A/B helper
4. `04-fast-windows-shell-mcp-blueprint.md` + `04-fast-windows-shell-runner.py` — 3-tool shell MCP blueprint and runnable Job Object + 37-key env allowlist runner & host benchmark
5. `05-typefully-dpapi-automation-recipe.md` — Multi-platform social scheduling with Typefully API v2 & zero plaintext keys

Built by **LgcY (@raiychuu)** · https://x.com/raiychuu
