# Architecture: Fast Windows Shell MCP (824ms -> 78ms -> 1.2ms)

## Measured Median Latencies on Windows 11
- Git Bash cold spawn: **824 ms** (plus random fork crashes under concurrent agents)
- PowerShell 5.1 spawn: **359 ms**
- One warm persistent hidden shell: **78 ms** (10.5x speedup)
- Direct read-only `git` invocation: **57 ms**
- Warm POSIX pool: **14 ms**
- In-process Python built-ins (`read`, `outline`, `slice`, `find`, `grep`, `jq`, `diff`, `stat`): **1.2 ms**

## Five Design Rules That Make It Safe & Fast
1. **Compress tool surface to 3 typed MCP tools:** `run`, `run_batch`, `session` (prevents 40-tool schema tax on every prompt).
2. **8.2KB diagnostic-first output digest:** Extract error lines, tracebacks, and test totals first before truncating bulky stdout; save full logs to temp with an FTS5 search handle.
3. **Zero focus steal:** Spawn every child process with `CREATE_NO_WINDOW`.
4. **Atomic Job Object containment:** Create suspended (`CREATE_SUSPENDED`), attach via `AssignProcessToJobObject`, then resume (`NtResumeProcess`) so no orphan subprocesses survive timeouts.
5. **37-key environment allowlist:** Never inherit parent shell secrets into agent child processes.

## Runnable Companion (`04-fast-windows-shell-runner.py`)
Zero-dependency Windows 11 runner implementing the 37-key environment allowlist, `CREATE_NO_WINDOW`, suspended Job Object containment (`CREATE_SUSPENDED` -> `AssignProcessToJobObject` -> `NtResumeProcess`), 8.2 KB diagnostic-first output digest, and a local latency benchmark:

```powershell
# Inspect the 37 allowlisted environment variable names
python pack/04-fast-windows-shell-runner.py env-keys

# Run a command hidden with Job Object cleanup and sanitized env
python pack/04-fast-windows-shell-runner.py run --timeout 15 -- git status --short

# Measure actual host latencies (in-process read/grep, direct git, cold PowerShell)
python pack/04-fast-windows-shell-runner.py bench --samples 5
```
