import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ApiPortableImportsTest(unittest.TestCase):
    def test_api_imports_without_windows_only_modules(self):
        # The API runs in a Linux container; the suites run on Windows. A fresh
        # process imports app.api.main with msvcrt/winreg/ctypes.windll absent.
        result = subprocess.run(
            [sys.executable, "-m", "tools.check_api_portable_imports"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        # 075 death history (GET/PUT) and 076 final tiebreak; production's
        # OpenAPI lists 128 paths (2026-11-03: +2 Showdown exports). 079 adds
        # League readiness, the J1 preparation and the own death history: 131.
        self.assertIn("158 routes", result.stdout)  # 094: five private automatic egg paths; 096: five more for the shared reward-egg queue.


if __name__ == "__main__":
    unittest.main()
