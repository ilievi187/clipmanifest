import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "clipmanifest.py"


def call(*args):
    return subprocess.run([sys.executable, str(CLI), *map(str, args)],
                          capture_output=True, text=True)


class InitTests(unittest.TestCase):
    def test_reports_sorted_paths_without_following_symlinks_or_hidden_files(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "media"
            root.mkdir()
            (root / "clips").mkdir()
            (root / ".hidden").mkdir()
            (root / "clips" / "Запис.MOV").touch()
            (root / "audio.wav").touch()
            (root / "notes.txt").touch()
            (root / ".hidden" / "track.wav").touch()
            (root / "alias.wav").symlink_to(root / "audio.wav")
            (root / "again").symlink_to(root / "clips", target_is_directory=True)
            result = call("--init", root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"clips": [
                {"path": "audio.wav"}, {"path": "clips/Запис.MOV"}
            ]})

    def test_output_is_new_and_in_the_scanned_directory(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "media"
            root.mkdir()
            (root / "a.mp4").touch()
            outside = Path(work) / "project.json"
            dest = root / "project.json"
            self.assertEqual(call("--init", root, "--output", outside).returncode, 2)
            self.assertFalse(outside.exists())
            r = call("--init", root, "--output", dest)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "")
            self.assertEqual(json.loads(dest.read_text()), {"clips": [{"path": "a.mp4"}]})
            before = dest.read_bytes()
            self.assertEqual(call("--init", root, "--output", dest).returncode, 2)
            self.assertEqual(dest.read_bytes(), before)

    def test_empty_directory_and_bad_argument_combinations(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            self.assertIn("no supported media", call("--init", root).stderr)
            self.assertEqual(call("--init", root, "project.json").returncode, 2)
            self.assertEqual(call("project.json", "--output", "new.json").returncode, 2)
