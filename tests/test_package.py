import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import package as packager


class PackageTests(unittest.TestCase):
    def test_suite_uses_public_allowlist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src/suite"
            source.mkdir(parents=True)
            for name in packager.SUITE_FILES:
                (source / name).write_text(name, encoding="utf-8")
            (source / "private-bios.rom").write_bytes(b"private")
            (source / "ZEDK_PREVIEW").write_text("", encoding="ascii")
            (source / "ZEDK_OEM_PREVIEW").write_text("", encoding="ascii")
            (source / "private").mkdir()
            (source / "private/firmware.fd").write_bytes(b"private")
            suite = root / "target/suite"
            with patch.object(packager, "ROOT", root):
                packager.copy_suite_files(suite)
            self.assertEqual(sorted(path.name for path in suite.iterdir()), sorted(packager.SUITE_FILES))
            for name in packager.SUITE_FILES:
                self.assertEqual((suite / name).read_text(encoding="utf-8"), name)

    def test_suite_rejects_missing_public_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src/suite"
            source.mkdir(parents=True)
            for name in packager.SUITE_FILES[:-1]:
                (source / name).write_text(name, encoding="utf-8")
            with patch.object(packager, "ROOT", root), self.assertRaises(FileNotFoundError):
                packager.copy_suite_files(root / "target/suite")

    def test_suite_rejects_symlinked_public_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src/suite"
            source.mkdir(parents=True)
            real = root / "private.txt"
            real.write_text("private", encoding="utf-8")
            for name in packager.SUITE_FILES[1:]:
                (source / name).write_text(name, encoding="utf-8")
            try:
                (source / packager.SUITE_FILES[0]).symlink_to(real)
            except OSError:
                self.skipTest("Creating symlinks requires host permission")
            self.assertTrue((source / packager.SUITE_FILES[0]).is_file())
            self.assertTrue((source / packager.SUITE_FILES[0]).is_symlink())
            with patch.object(packager, "ROOT", root), self.assertRaisesRegex(FileNotFoundError, packager.SUITE_FILES[0]):
                packager.copy_suite_files(root / "target/suite")
            (source / packager.SUITE_FILES[0]).unlink()
            (source / packager.SUITE_FILES[0]).write_text("public", encoding="utf-8")
            with patch.object(packager, "ROOT", root):
                packager.copy_suite_files(root / "target/valid-suite")

    def test_dirty_state_checks_tracked_files_and_changed_submodule_commits(self):
        with patch.object(packager.subprocess, "check_output", return_value="") as command:
            self.assertFalse(packager.tracked_dirty(ROOT))
        self.assertEqual(command.call_args.args[0][-2:], ["--untracked-files=no", "--ignore-submodules=dirty"])
        with patch.object(packager.subprocess, "check_output", return_value=" M dependencies/edk2\n"):
            self.assertTrue(packager.tracked_dirty(ROOT))

    def test_suite_checks_symlink_status_before_copying_existing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src/suite"
            source.mkdir(parents=True)
            for name in packager.SUITE_FILES:
                (source / name).write_text(name, encoding="utf-8")
            with patch.object(packager, "ROOT", root), patch.object(Path, "is_symlink", return_value=True):
                with self.assertRaisesRegex(FileNotFoundError, packager.SUITE_FILES[0]):
                    packager.copy_suite_files(root / "target/suite")


if __name__ == "__main__":
    unittest.main()
