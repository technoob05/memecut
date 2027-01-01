"""Offline cue-sheet contract; all media are synthetic silent color frames."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import memecut as m


class Cues(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.media = self.project / "video.mp4"
        m.run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
              "color=red:s=96x64:r=30:d=33", "-pix_fmt", "yuv420p", self.media)
        self.sheet = {"duration": 33, "markers": [
            {"at": 0, "label": "hook"},
            {"at": 3.5, "label": "reveal", "transition": "cut"},
            {"at": 32, "label": "outro"},
        ]}
        self.cue_file = self.root / "cues.json"
        self.project_file = self.project / "project.json"
        self.original = {"items": [], "fit": "whole"}
        self.project_file.write_text(json.dumps(self.original))

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, str(Path(m.__file__).resolve()), "--project", str(self.project), *args],
            env={**os.environ, "MEMECUT_HOME": str(self.root / "home")},
            capture_output=True, text=True, timeout=60,
        )

    def import_sheet(self, sheet):
        self.cue_file.write_text(json.dumps(sheet), encoding="utf-8")
        return self.cli("--import-cues", str(self.cue_file))

    def test_import_roundtrip_and_export(self):
        r = self.import_sheet(self.sheet)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["cues"], self.sheet)
        self.assertFalse((self.project / "memecut.mp4").exists())
        studio = m.Studio(self.project)
        self.assertEqual(studio.state()["project"], {**self.original, "cues": self.sheet})
        studio.save_project(studio.state()["project"])
        self.assertEqual(json.loads(self.project_file.read_text())["cues"], self.sheet)
        r = self.cli("--export")
        self.assertEqual(r.returncode, 0, r.stderr)
        receipt = json.loads(r.stdout)
        self.assertEqual(receipt["cues"], self.sheet)
        self.assertAlmostEqual(receipt["dur"], 33, delta=.1)

    def test_invalid_imports_preserve_project(self):
        cases = [
            {"label": "missing"},
            {"at": float("nan"), "label": "nan"},
            {"at": float("inf"), "label": "inf"},
            {"at": -1, "label": "negative"},
            {"at": True, "label": "bool"},
            {"at": "1", "label": "string"},
            {"at": 33, "label": "end"},
            {"at": 34, "label": "outside"},
            {"at": 1, "label": ""},
        ]
        sheets = [{"duration": 33, "markers": [cue]} for cue in cases]
        sheets += [{"duration": 33, "markers": [{"at": a, "label": "a"}, {"at": b, "label": "b"}]}
                   for a, b in [(2, 1), (1, 1), (1, 1.001)]]
        sheets += [{"duration": 32, "markers": []}, {"markers": []}, {"duration": 33, "markers": {}}]
        previous = self.project_file.read_bytes()
        for sheet in sheets:
            with self.subTest(sheet=sheet):
                r = self.import_sheet(sheet)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("cue", r.stderr)
                self.assertEqual(self.project_file.read_bytes(), previous)

    def test_revalidate_after_duration_change(self):
        r = self.import_sheet(self.sheet)
        self.assertEqual(r.returncode, 0, r.stderr)
        m.run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
              "color=red:s=96x64:r=30:d=32", "-pix_fmt", "yuv420p", self.media)
        with self.assertRaisesRegex(ValueError, "duration"):
            m.Studio(self.project).state()
        r = self.cli("--export")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("duration", r.stderr)
        self.assertFalse((self.project / "memecut.mp4").exists())
        corrected = copy.deepcopy(self.sheet)
        corrected["duration"] = 32
        corrected["markers"][-1]["at"] = 31
        self.assertEqual(self.import_sheet(corrected).returncode, 0)
        self.assertEqual(m.Studio(self.project).state()["project"]["cues"], corrected)

    def test_existing_project_without_cues(self):
        studio = m.Studio(self.project)
        self.assertEqual(studio.state()["project"], self.original)
        studio.save_project(self.original)
        r = self.cli("--export")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("cues", json.loads(r.stdout))
        self.assertAlmostEqual(json.loads(r.stdout)["dur"], 33, delta=.1)


if __name__ == "__main__":
    unittest.main()
