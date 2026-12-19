"""Zero-dependency Windows contained shell runner and latency benchmark.

Implements the core runtime rules from `04-fast-windows-shell-mcp-blueprint.md`:
- Explicit 37-key Windows environment allowlist (blocks inherited API keys/tokens)
- Hidden execution (`CREATE_NO_WINDOW`) with zero focus steal
- Atomic Win32 Job Object containment (`CREATE_SUSPENDED` -> `AssignProcessToJobObject` -> `NtResumeProcess`)
  so timeouts and exits terminate the entire subprocess tree with zero orphans
- 8.2 KB diagnostic-first output digest (prioritizes tracebacks, errors, and summaries)
- Local `bench` subcommand to measure real cold shell vs direct/in-process latencies on your host
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import time

DIGEST_BUDGET_BYTES = 8200
DEFAULT_TIMEOUT_SECONDS = 30.0

# Explicit 37-key safe Windows environment allowlist (never inherits API keys or cloud tokens).
SAFE_ENV_KEYS: tuple[str, ...] = (
    "ALLUSERSPROFILE",
    "APPDATA",
    "CARGO_HOME",
    "COMMONPROGRAMFILES",
    "COMMONPROGRAMFILES(X86)",
    "COMMONPROGRAMW6432",
    "COMPUTERNAME",
    "COMSPEC",
    "GIT_EXEC_PATH",
    "HOME",
    "HOMEDRIVE",
    "HOMEPATH",
    "LANG",
    "LC_ALL",
    "LOCALAPPDATA",
    "NO_COLOR",
    "NUMBER_OF_PROCESSORS",
    "OS",
    "PATH",
    "PATHEXT",
    "PROCESSOR_ARCHITECTURE",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMW6432",
    "PYTHONIOENCODING",
    "PYTHONUTF8",
    "RUSTUP_HOME",
    "SYSTEMDRIVE",
    "SYSTEMROOT",
    "TEMP",
    "TERM",
    "TMP",
    "USERDOMAIN",
    "USERNAME",
    "USERPROFILE",
    "WINDIR",
)

assert len(SAFE_ENV_KEYS) == 37

_DIAG_RE = re.compile(r"(traceback|error|exception|failed|fatal|assert|panic|warning:)", re.IGNORECASE)

CREATE_NO_WINDOW = 0x08000000
CREATE_SUSPENDED = 0x00000004
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class RunnerError(RuntimeError):
    """Raised when Win32 Job Object setup or command launch fails."""


def build_safe_env(extra: dict[str, str] | None = None, *, source: dict[str, str] | None = None) -> dict[str, str]:
    """Return a clean environment restricted strictly to SAFE_ENV_KEYS (+ explicit overrides)."""
    src = os.environ if source is None else source
    allowed = {k.upper() for k in SAFE_ENV_KEYS}
    env = {k: v for k, v in src.items() if k.upper() in allowed}
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if extra:
        env.update(extra)
    return env


def digest_output(stdout: str, stderr: str, *, max_bytes: int = DIGEST_BUDGET_BYTES) -> str:
    """Compact output to <= max_bytes while prioritizing errors and tracebacks first."""
    combined = stdout if not stderr else (f"{stdout}\n[stderr]\n{stderr}" if stdout else f"[stderr]\n{stderr}")
    encoded = combined.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return combined

    lines = combined.splitlines()
    diag_lines = [line for line in lines if _DIAG_RE.search(line)]
    sections: list[str] = []
    if diag_lines:
        sections.append("--- diagnostics ---\n" + "\n".join(diag_lines[:40]))
    head = "\n".join(lines[:20])
    tail = "\n".join(lines[-25:])
    sections.append(f"--- head ---\n{head}\n--- tail ---\n{tail}")
    summary = f"[truncated {len(encoded)} bytes -> <= {max_bytes} bytes]\n" + "\n".join(sections)
    return summary.encode("utf-8", errors="replace")[:max_bytes].decode("utf-8", errors="ignore")


def _create_kill_on_close_job() -> int:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise RunnerError(f"CreateJobObjectW failed (win32 error {ctypes.get_last_error()})")
    info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = kernel32.SetInformationJobObject(
        job,
        JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok:
        err = ctypes.get_last_error()
        kernel32.CloseHandle(job)
        raise RunnerError(f"SetInformationJobObject failed (win32 error {err})")
    return int(job)


def _attach_and_resume(job: int, proc_handle: int) -> None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    ntdll.NtResumeProcess.restype = ctypes.c_long

    if not kernel32.AssignProcessToJobObject(job, proc_handle):
        raise RunnerError(f"AssignProcessToJobObject failed (win32 error {ctypes.get_last_error()})")
    status = ntdll.NtResumeProcess(proc_handle)
    if status != 0:
        raise RunnerError(f"NtResumeProcess failed (NTSTATUS 0x{status & 0xFFFFFFFF:08X})")


def _close_job(job: int, *, terminate: bool = False) -> None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    if terminate:
        kernel32.TerminateJobObject(job, 1)
    kernel32.CloseHandle(job)


def run_contained(
    command: list[str],
    *,
    cwd: str | Path | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    extra_env: dict[str, str] | None = None,
    max_bytes: int = DIGEST_BUDGET_BYTES,
) -> dict:
    """Run a command hidden with safe allowlisted env and atomic Job Object cleanup on Windows."""
    if not command:
        raise RunnerError("command cannot be empty")
    env = build_safe_env(extra_env)
    start = time.perf_counter()
    timed_out = False
    job = _create_kill_on_close_job() if os.name == "nt" else None
    flags = (CREATE_NO_WINDOW | CREATE_SUSPENDED) if os.name == "nt" else 0
    proc: subprocess.Popen[str] | None = None

    try:
        try:
            proc = subprocess.Popen(
                command,
                cwd=str(cwd) if cwd else None,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=flags,
            )
        except FileNotFoundError as exc:
            raise RunnerError(f"command not found: '{command[0]}'") from exc

        if job is not None:
            _attach_and_resume(job, int(proc._handle))

        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            if job is not None:
                _close_job(job, terminate=True)
                job = None
            else:
                proc.kill()
            stdout_raw, stderr_raw = proc.communicate()
            stdout = (exc.stdout or "") + (stdout_raw or "")
            stderr = (exc.stderr or "") + (stderr_raw or "")
    finally:
        if job is not None:
            _close_job(job, terminate=True)

    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
    return {
        "returncode": -1 if timed_out else int(proc.returncode if proc is not None else -1),
        "timed_out": timed_out,
        "elapsed_ms": elapsed_ms,
        "digest": digest_output(stdout, stderr, max_bytes=max_bytes),
    }


def _median_ms(fn, samples: int) -> float:
    times = []
    for _ in range(samples):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000.0)
    return round(statistics.median(times), 2)


def run_benchmark(samples: int = 5) -> dict:
    """Measure real host latencies across cold shell spawn, direct git, and in-process Python."""
    results: dict[str, float | None] = {}
    here = Path(__file__)

    results["in_process_read_grep_ms"] = _median_ms(
        lambda: "SAFE_ENV_KEYS" in here.read_text(encoding="utf-8"),
        samples,
    )
    git_exe = shutil.which("git")
    if git_exe:
        results["direct_git_version_ms"] = _median_ms(
            lambda: run_contained([git_exe, "--version"], timeout=10.0),
            samples,
        )
    else:
        results["direct_git_version_ms"] = None

    ps_exe = shutil.which("powershell.exe") or shutil.which("pwsh")
    if ps_exe:
        results["cold_powershell_ms"] = _median_ms(
            lambda: run_contained([ps_exe, "-NoProfile", "-Command", "Write-Output ok"], timeout=15.0),
            samples,
        )
    else:
        results["cold_powershell_ms"] = None

    return {"samples": samples, "platform": sys.platform, "env_allowlist_count": len(SAFE_ENV_KEYS), "medians": results}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="win-shell-runner", description="Contained Windows shell runner and benchmark")
    sub = parser.add_subparsers(dest="action", required=True)

    p_run = sub.add_parser("run", help="run a command hidden under a Job Object and 37-key env allowlist")
    p_run.add_argument("--cwd", default=None, help="working directory")
    p_run.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS, help="timeout in seconds")
    p_run.add_argument("--max-bytes", type=int, default=DIGEST_BUDGET_BYTES, help="max output digest size in bytes")
    p_run.add_argument("command", nargs=argparse.REMAINDER)

    p_bench = sub.add_parser("bench", help="measure real host shell vs in-process latencies")
    p_bench.add_argument("--samples", type=int, default=5, help="number of iterations per benchmark")

    sub.add_parser("env-keys", help="print the 37 allowlisted environment variable names")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.action == "env-keys":
            print(json.dumps(list(SAFE_ENV_KEYS), indent=2))
            return 0
        if args.action == "bench":
            print(json.dumps(run_benchmark(samples=max(1, args.samples)), indent=2))
            return 0
        if args.action == "run":
            cmd = list(args.command)
            if cmd and cmd[0] == "--":
                cmd = cmd[1:]
            res = run_contained(cmd, cwd=args.cwd, timeout=args.timeout, max_bytes=args.max_bytes)
            print(json.dumps(res, indent=2))
            return 0 if (not res["timed_out"] and res["returncode"] == 0) else 1
        return 1
    except RunnerError as exc:
        print(f"win-shell-runner: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
