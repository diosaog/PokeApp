"""Every emulator family discovery recognizes also prevents physical writes."""

import unittest

from app.launcher.discovery import EMULATOR_KEYS
from app.launcher.write_files import WindowsWriteFiles, WriteSafetyError


class EmulatorClosureCoverageTests(unittest.TestCase):
    def test_all_discovered_emulator_families_require_full_process_exit(self):
        # Discovery and the write boundary are maintained separately. Exercise
        # actual guard behavior so a newly discovered fork cannot silently
        # qualify for an unattended write while its process remains open.
        for family in EMULATOR_KEYS:
            for name in (family + ".exe", family.upper() + "-QT.EXE"):
                with self.subTest(process=name):
                    files = WindowsWriteFiles(process_names=lambda: ("explorer.exe", name))
                    with self.assertRaises(WriteSafetyError) as error:
                        files.assert_closed(True)
                    self.assertEqual("EMULATOR_RUNNING", error.exception.code)

    def test_borked3ds_background_process_still_blocks_even_without_game_window(self):
        files = WindowsWriteFiles(process_names=lambda: ("Borked3DS.exe",))
        with self.assertRaises(WriteSafetyError) as error:
            files.assert_closed(True)
        self.assertEqual("EMULATOR_RUNNING", error.exception.code)


if __name__ == "__main__":
    unittest.main()
