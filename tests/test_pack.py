import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

PACK_DIR = Path(__file__).resolve().parent.parent / "pack"


def _load_module(name: str, filename: str):
    path = PACK_DIR / filename
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class HarnessPackTest(unittest.TestCase):
    def test_01_vault_is_sanitized_and_cli_works(self):
        src = (PACK_DIR / "01-win32-dpapi-agent-vault.py").read_text(encoding="utf-8")
        self.assertNotIn("Omny Automation", src)
        self.assertNotIn(".omny/automation", src)
        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "vault.dpapi.json"
            proc = subprocess.run(
                [sys.executable, str(PACK_DIR / "01-win32-dpapi-agent-vault.py"), "--path", str(vpath), "list"],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["configured_count"], 0)

    def test_03_pixel_qa_detects_single_pixel_shift_and_creates_blind_pair(self):
        qa = _load_module("pixel_qa_mod", "03-8x-pixel-crop-ui-qa.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # Create two 16x16 RGBA PNGs differing by a single 1px vertical shift
            def _make_img(y_bar: int):
                buf = bytearray(b"\x10\x12\x18\xff" * (16 * 16))
                for x in range(4, 12):
                    idx = (y_bar * 16 + x) * 4
                    buf[idx : idx + 4] = b"\xff\xff\xff\xff"
                return qa.RawRGBA(16, 16, buf)

            before_path = tmp_dir / "before.png"
            after_path = tmp_dir / "after.png"
            # Test stdlib PNG writer/reader directly so zero-dep path is verified too
            qa._write_png_stdlib(_make_img(6), before_path)
            qa._write_png_stdlib(_make_img(7), after_path)

            loaded_before = qa._read_png_stdlib(before_path)
            loaded_after = qa._read_png_stdlib(after_path)
            stats, _ = qa.compute_diff(loaded_before, loaded_after, threshold=4)
            self.assertEqual(stats["changed_pixels"], 16)
            self.assertEqual(stats["changed_bbox"], [4, 6, 8, 2])

            diff_out = tmp_dir / "diff8x.png"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = qa.main(["diff", str(before_path), str(after_path), "--scale", "8", "-o", str(diff_out)])
            self.assertEqual(rc, 0)
            self.assertTrue(diff_out.is_file())
            diff_img = qa.load_image(diff_out)
            # 3 panels of 16*8=128px plus two 8px gaps
            self.assertEqual((diff_img.width, diff_img.height), (128 * 3 + 16, 128))

            blind_out = tmp_dir / "blind.png"
            key_out = tmp_dir / "key.json"
            with contextlib.redirect_stdout(io.StringIO()):
                rc2 = qa.main([
                    "blind", str(before_path), str(after_path),
                    "--scale", "8", "--seed", "7",
                    "-o", str(blind_out), "--key-out", str(key_out),
                ])
            self.assertEqual(rc2, 0)
            key = json.loads(key_out.read_text(encoding="utf-8"))
            self.assertEqual({key["left"], key["right"]}, {"before", "after"})

    def test_04_runner_strips_secrets_and_kills_process_tree_on_timeout(self):
        runner = _load_module("shell_runner_mod", "04-fast-windows-shell-runner.py")
        self.assertEqual(len(runner.SAFE_ENV_KEYS), 37)

        # Verify secret env vars are stripped by the allowlist
        old_val = os.environ.get("FAKE_OPENAI_SECRET_TEST")
        os.environ["FAKE_OPENAI_SECRET_TEST"] = "sk-should-never-leak"
        try:
            res = runner.run_contained(
                [sys.executable, "-c", "import os; print(os.environ.get('FAKE_OPENAI_SECRET_TEST', 'ABSENT'))"],
                timeout=10.0,
            )
            self.assertEqual(res["returncode"], 0)
            self.assertFalse(res["timed_out"])
            self.assertEqual(res["digest"].strip(), "ABSENT")
        finally:
            if old_val is None:
                os.environ.pop("FAKE_OPENAI_SECRET_TEST", None)
            else:
                os.environ["FAKE_OPENAI_SECRET_TEST"] = old_val

        # Verify diagnostic-first digest keeps error lines under 8.2 KB budget
        big_stdout = "\n".join(f"noise line {i}" for i in range(600))
        big_stderr = "Traceback (most recent call last):\nAssertionError: ledger drift detected"
        digest = runner.digest_output(big_stdout, big_stderr, max_bytes=1200)
        self.assertLessEqual(len(digest.encode("utf-8")), 1200)
        self.assertIn("AssertionError: ledger drift detected", digest)

        # Verify timeout kills both parent and spawned grandchild via Win32 Job Object
        if os.name == "nt":
            with tempfile.TemporaryDirectory() as tmp:
                pid_file = Path(tmp) / "child.pid"
                spawn_script = (
                    "import subprocess, sys, time; "
                    f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
                    f"open(r'{pid_file}', 'w').write(str(p.pid)); "
                    "time.sleep(30)"
                )
                res_to = runner.run_contained([sys.executable, "-c", spawn_script], timeout=1.5)
                self.assertTrue(res_to["timed_out"])
                self.assertTrue(pid_file.is_file(), "spawned parent did not record grandchild pid before timeout")
                time.sleep(0.2)
                child_pid = int(pid_file.read_text(encoding="utf-8").strip())
                import ctypes
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                handle = kernel32.OpenProcess(0x1000, False, child_pid)  # PROCESS_QUERY_LIMITED_INFORMATION
                if handle:
                    code = ctypes.c_ulong()
                    kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
                    kernel32.CloseHandle(handle)
                    self.assertNotEqual(code.value, 259, "grandchild process survived Job Object termination")


if __name__ == "__main__":
    unittest.main()
