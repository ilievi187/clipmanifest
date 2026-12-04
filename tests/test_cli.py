import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "clipmanifest.py"


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class ClipManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.root = Path(cls.folder.name) / "project"
        cls.root.mkdir()
        cls.media = cls.root / "sample with spaces.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=blue:size=32x24:rate=30000/1001",
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                        "-t", "0.12", "-c:v", "ffv1", "-c:a", "pcm_s16le", str(cls.media)],
                       check=True)

    def cli(self, rows, *_extra):
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"clips": rows}), encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), str(manifest), *_extra],
                              capture_output=True, text=True, timeout=30)

    def test_exact_metadata_and_human_report(self):
        rows = [{"path": self.media.name, "width": 32, "height": 24,
                 "fps": "30000/1001", "sample_rate": 48000}]
        result = self.cli(rows)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK", result.stdout)

    def test_mismatch_and_missing_json(self):
        rows = [{"path": self.media.name, "width": 99, "height": 1080,
                 "fps": 30, "sample_rate": 44100}, {"path": "absent.mkv"}]
        result = self.cli(rows, "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        observed, missing = json.loads(result.stdout)
        self.assertEqual(observed["actual"], {"width": 32, "height": 24,
                         "fps": "30000/1001", "sample_rate": 48000})
        self.assertEqual({issue["field"] for issue in observed["issues"]},
                         {"width", "height", "fps", "sample_rate"})
        self.assertEqual(missing["issues"][0]["code"], "missing")

    def test_external_symlink_not_probed(self):
        external = self.root.parent / "outside.mkv"
        external.write_bytes(self.media.read_bytes())
        link = self.root / "symlink.mkv"
        link.symlink_to(external)
        result = self.cli([{"path": link.name}], "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)[0]["issues"][0]["code"], "not-local-file")

    def test_invalid_fps_path_and_field(self):
        for row in ({"path": self.media.name, "fps": "24/0"},
                    {"path": "../outside.mkv"},
                    {"path": self.media.name, "sample_rate": True},
                    {"path": self.media.name, "widht": 32}):
            with self.subTest(row=row):
                self.assertEqual(self.cli([row]).returncode, 2)

    def test_corrupt_media_is_reported(self):
        bad = self.root / "bad.mkv"
        bad.write_bytes(b"synthetic invalid media")
        result = self.cli([{"path": bad.name}], "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)[0]["issues"][0]["code"], "probe-failed")


if __name__ == "__main__":
    unittest.main()
