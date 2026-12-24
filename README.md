<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/pack-hero-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/pack-hero-light.png">
  <img alt="LgcY Agent Harness Pack: five measured production files for Claude, Codex, and Gemini on Windows 11" src="docs/assets/pack-hero-dark.png" width="100%">
</picture>

<br>

**Five zero-secret production files extracted from daily Claude, Codex, and Gemini runs on Windows 11, backed by measured latency, UI accuracy, and token-burn benchmarks.**

<p>
  <a href="https://lgcy-v2.github.io/lgcy-agent-harness-pack/"><img src="https://img.shields.io/badge/Open_Live_Drop_Portal-lgcy--v2.github.io-4f46e5?style=for-the-badge" alt="Open Live Drop Portal"></a>
  <a href="https://lgcy-v2.github.io/lgcy-agent-harness-pack/lgcy-agent-harness-pack-v1.zip"><img src="https://img.shields.io/badge/Download_v1_ZIP-19_KB-0284c7?style=for-the-badge" alt="Download v1 ZIP"></a>
</p>

<p>
  <a href="https://github.com/LgcY-v2/lgcy-agent-harness-pack/tree/main/pack"><img src="https://img.shields.io/badge/Files-5_Production_Modules-0f172a?style=flat-square&labelColor=1e293b" alt="5 Production Modules"></a>
  <a href="#measured-benchmarks"><img src="https://img.shields.io/badge/Platform-Windows_11-0f172a?style=flat-square&labelColor=1e293b" alt="Windows 11"></a>
  <a href="https://github.com/LgcY-v2/lgcy-agent-harness-pack/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-0f172a?style=flat-square&labelColor=1e293b" alt="MIT License"></a>
</p>

<p>
  <a href="#measured-benchmarks">Benchmarks</a> &middot;
  <a href="#whats-inside-the-pack">5-File Inventory</a> &middot;
  <a href="#install-in-30-seconds">30-Second Install</a> &middot;
  <a href="#ecosystem">Ecosystem</a>
</p>

</div>

Most agent setups lose speed, accuracy, and tokens to three predictable Windows bottlenecks: cold shell spawns, blind 1x visual reviews, and flat high-effort prompt burn. Every file in this pack isolates one of those failure modes in plain Markdown or zero-dependency Python so you can inspect the full archive in two minutes and drop it straight into your workspace.

## Measured Benchmarks

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/pack-bench-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/pack-bench-light.png">
  <img alt="Measured Windows 11 benchmarks: 824ms to 78ms warm shell and 1.2ms built-ins, 11 of 12 1px UI bugs caught in one test at 8x crop vs 1 of 36 at 1x, and 51% to 59% lower token burn" src="docs/assets/pack-bench-dark.png" width="100%">
</picture>
</div>

## What's Inside the Pack

Every file in [`pack/`](pack/) is sanitized, dependency-free, and scoped to one concrete operational gain:

| # | File | Measured ROI / Guarantee | What it solves | Drop target |
| --- | --- | --- | --- | --- |
| 1 | [`01-win32-dpapi-agent-vault.py`](pack/01-win32-dpapi-agent-vault.py) | 0 bytes plaintext on disk or in agent context (stdlib-only) | Standalone Win32 `CryptProtectData` vault + CLI (`set`, `list`, `delete`, `exec`), lockfile-serialized atomic writes, and fail-closed corruption checks | `tools/dpapi_vault.py` or standalone repo |
| 2 | [`02-perspective-handoff-and-token-roi.md`](pack/02-perspective-handoff-and-token-roi.md) | -51% to -59% token burn; 4/4 patches audited in 2.92 min | 4-part perspective handoff filter, `progress_per_1k_tokens` audits, Skills 2.0 Rule of Three, and `medium` tiering with fresh blind readers | `.agents/skills/` or `AGENTS.md` |
| 3 | [`03-8x-pixel-crop-ui-qa-protocol.md`](pack/03-8x-pixel-crop-ui-qa-protocol.md) + [`03-8x-pixel-crop-ui-qa.py`](pack/03-8x-pixel-crop-ui-qa.py) | 1/36 to 11/12 1px bug detection in one test (0 false alarms) | 100%/125% DPI protocol plus runnable zero-dep 8x nearest-neighbor `crop`, rest+300ms pixel `diff`, and randomized `blind` A/B pair generator | `.agents/skills/` + `tools/` |
| 4 | [`04-fast-windows-shell-mcp-blueprint.md`](pack/04-fast-windows-shell-mcp-blueprint.md) + [`04-fast-windows-shell-runner.py`](pack/04-fast-windows-shell-runner.py) | 10.5x shell speedup (824ms to 78ms; 1.2ms built-ins) | Architecture spec plus runnable hidden Win32 Job Object runner (`CREATE_SUSPENDED` + `AssignProcessToJobObject` + `NtResumeProcess`), explicit 37-key env allowlist, 8.2 KB diagnostic-first digest, and local `bench` | `tools/` or custom MCP shell |
| 5 | [`05-typefully-dpapi-automation-recipe.md`](pack/05-typefully-dpapi-automation-recipe.md) | 1 API call to 6 platforms; 0 plaintext tokens | Multi-platform X/LinkedIn/Threads/Bluesky/Mastodon/Substack scheduling with Typefully API v2, off-round-minute queues, and S3 presigned upload fix | Automation worker / social publishing pipeline |

## Install in 30 Seconds

### One-line download (curl)

```bash
curl -LO https://lgcy-v2.github.io/lgcy-agent-harness-pack/lgcy-agent-harness-pack-v1.zip && unzip -q lgcy-agent-harness-pack-v1.zip
```

### One-line download (Windows PowerShell)

```powershell
Invoke-WebRequest "https://lgcy-v2.github.io/lgcy-agent-harness-pack/lgcy-agent-harness-pack-v1.zip" -OutFile "lgcy-agent-harness-pack-v1.zip"; Expand-Archive "lgcy-agent-harness-pack-v1.zip" -DestinationPath "." -Force
```

### Drop into your agent workspace

Copy the protocol Markdown files directly into your workspace skill folder (or append them to `AGENTS.md` / `CLAUDE.md`), and initialize the Win32 DPAPI vault:

```powershell
# 1. Install the two Markdown operational protocols into your workspace skills folder
New-Item -ItemType Directory -Force ".agents\skills\lgcy-harness" | Out-Null
Copy-Item "lgcy-agent-harness-pack-v1\02-perspective-handoff-and-token-roi.md" ".agents\skills\lgcy-harness\"
Copy-Item "lgcy-agent-harness-pack-v1\03-8x-pixel-crop-ui-qa-protocol.md" ".agents\skills\lgcy-harness\"

# 2. Verify the Win32 DPAPI vault, pixel QA helper, and shell runner immediately (zero pip installs required)
python lgcy-agent-harness-pack-v1\01-win32-dpapi-agent-vault.py list
python lgcy-agent-harness-pack-v1\04-fast-windows-shell-runner.py bench --samples 3
```

Run the pack's test suite from a local checkout:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

Prefer an interactive browser view before downloading? Open the live portal at [https://lgcy-v2.github.io/lgcy-agent-harness-pack/](https://lgcy-v2.github.io/lgcy-agent-harness-pack/).

## Why Each Protocol Holds Up in Daily Use

### Warm shell containment (`pack/04`)
Cold Git Bash spawns average 824 ms on Windows 11 and occasionally fork-fail under concurrent agent turns. Keeping one warm hidden session cuts median latency to 78 ms (14 ms for warm POSIX pool calls, 1.2 ms for in-process Python built-ins like `grep`, `find`, `diff`, and `jq`). Spawning processes suspended and attaching them via `AssignProcessToJobObject` stops timed-out children from leaking orphan processes.

### 8x hard-pixel UI QA (`pack/03`)
Frontier models caught only 1 of 36 single-pixel shifts on full-window 1x screenshots. Switching to 8x nearest-neighbor crops at both 100% and 125% DPI raised detection to 11 of 12 in one test with zero false alarms, paired with a rest-vs-300ms settle diff to catch Chromium text snapping sharp after transform animations end.

### Token ROI and blind review (`pack/02`)
Defaulting standard implementation and review seats to `medium` effort cut token burn by 51% to 59%, escalating to `xhigh` only when replay checks drop. Sending diff-only patches without author rationale to a fresh reader caught defects across 4 of 4 audited patches in 2.92 minutes. Compiling any workflow that runs cleanly three times into a CLI command drops run four to zero reasoning tokens.

### DPAPI-backed social publishing (`pack/05`)
The Typefully recipe seals `typefully_api_key` inside Win32 DPAPI and avoids the Python `urllib.request` HTTP 403 pitfall on presigned S3 media uploads by sending clean PUT requests via `http.client` with no auto-injected `Content-Type` header.

## Ecosystem

- **[win-dpapi-agent-vault](https://github.com/LgcY-v2/win-dpapi-agent-vault)**: Standalone Python package, CLI entry point (`dpapi-vault`), and full `unittest` suite for the Win32 DPAPI vault included in `pack/01`.
- **[Live Drop Portal](https://lgcy-v2.github.io/lgcy-agent-harness-pack/)**: Hosted download page for `lgcy-agent-harness-pack-v1.zip`.
- **Built by LgcY**: [x.com/raiychuu](https://x.com/raiychuu) &middot; [lgcy.dev](https://lgcy.dev)

## License

MIT. See [LICENSE](LICENSE).
