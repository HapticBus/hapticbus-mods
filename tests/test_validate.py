#!/usr/bin/env python3
"""Tests for scripts/validate.py: mods that must pass and mods that must be refused.

Usage: python -m unittest discover -s tests
Every case is built in a temporary folder from the example mods, so no broken mod
and no forbidden file is ever stored in this repository.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def example(name, mod_id="case"):
    data = json.loads((REPO / "mods" / "_examples" / name / "mod.json").read_text(encoding="utf-8"))
    data["id"] = mod_id
    return data


class ValidatorTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="hapticbus-test-"))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "schema").mkdir()
        shutil.copy(REPO / "schema" / "mod.schema.json", self.root / "schema")

    def add_mod(self, data, folder="case", files=None):
        """Replace mods/<folder> with this mod. files: {name: bytes} to put next to mod.json."""
        path = self.root / "mods" / folder
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True)
        (path / "mod.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        for name, content in (files or {}).items():
            (path / name).write_bytes(content)

    def check(self, errors=(), warnings=()):
        """Run the validator. Each text must match one message, and there must be no other messages."""
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
        env["PYTHONUTF8"] = "1"
        run = subprocess.run([sys.executable, str(REPO / "scripts" / "validate.py"), str(self.root)],
                             capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertEqual(run.stderr, "")
        for label, expected in (("[ERROR]", errors), ("[WARNING]", warnings)):
            found = [line for line in run.stdout.splitlines() if line.startswith(label)]
            self.assertEqual(len(found), len(expected), run.stdout)
            for text in expected:
                self.assertTrue(any(text in line for line in found), f"{text!r} not in:\n{run.stdout}")
        self.assertEqual(run.returncode, 1 if errors else 0, run.stdout)

    # ---- repository rules -------------------------------------------------

    def test_examples_are_valid(self):
        for name in ("example-lv1", "example-lv2"):
            with self.subTest(name):
                self.add_mod(example(name))
                self.check()

    def test_id_must_equal_folder_name(self):
        self.add_mod(example("example-lv1", "another-name"))
        self.check(errors=["id 'another-name' must equal the folder name 'case'"])

    def test_two_mods_for_one_executable(self):
        first, second = example("example-lv1", "mod-a"), example("example-lv1", "mod-b")
        second["game"]["executables"] = ["EXAMPLEGAME.exe"]  # Windows ignores case
        self.add_mod(first, "mod-a")
        self.add_mod(second, "mod-b")
        self.check(errors=["'EXAMPLEGAME.exe' is already claimed by mod 'mod-a'"])

    def test_anti_cheat_needs_an_offline_mode(self):
        for label, anti_cheat in (("missing", {"type": "eac"}),
                                  ("false", {"type": "battleye", "offlineModeAvailable": False})):
            with self.subTest(label):
                data = example("example-lv1")
                data["game"]["antiCheat"] = anti_cheat
                self.add_mod(data)
                self.check(errors=["Games with active anti-cheat are only accepted"])

    def test_level_2_needs_a_mapping(self):
        data = example("example-lv2")
        del data["mapping"]
        self.add_mod(data)
        self.check(errors=["'mapping' is a required property"])

    def test_target_is_a_name_or_an_id(self):
        data = example("example-lv1")
        data["routing"]["rules"][0]["target"] = {"kind": "bus", "name": "Music*", "id": 1}
        self.add_mod(data)
        self.check(errors=["routing/rules/0/target"])

    def test_only_data_files_in_a_mod_folder(self):
        for name in ("helper.dll", "setup.exe", "shot.wav", "notes.txt"):
            with self.subTest(name):
                self.add_mod(example("example-lv1"), files={name: b"fake"})
                self.check(errors=[f"File not allowed in a mod folder: {name}"])

    def test_readme_files_are_allowed(self):
        self.add_mod(example("example-lv1"), files={"README.md": b"notes", "README.zh-TW.md": b"notes"})
        self.check()

    # ---- outputs.analysis -------------------------------------------------

    def analysis_mod(self, outputs=None, entry=None):
        """The Lv2 example with its analysis settings replaced."""
        data = copy.deepcopy(example("example-lv2"))
        del data["outputs"]["analysis"], data["mapping"][0]["analysis"]
        data["outputs"].update(outputs or {})
        if entry is not None:
            data["mapping"][1]["analysis"] = entry
        self.add_mod(data)

    def test_analysis_accepts(self):
        limits = {
            "envelope": {"attackMs": 1, "releaseMs": 500},
            "gate": {"thresholdDb": 0},
            "compressor": {"thresholdDb": -60, "ratio": 20},
            "curve": {"gamma": 0.3},
            "frequency": {"analysisBandHz": [20, 20000], "crossoverHz": 400, "tactileRangeHz": [20, 1000]},
            "emphasis": {"enabled": False, "sensitivity": 1, "strength": 2, "minIntervalMs": 10},
        }
        for label, outputs, entry in (
            ("nothing set", None, None),
            ("empty", {"analysis": {}}, None),
            ("values at their limits", {"analysis": limits}, None),
            ("one field in a mapping entry", None, {"frequency": {"crossoverHz": 200}}),
        ):
            with self.subTest(label):
                self.analysis_mod(outputs, entry)
                self.check()

    def test_analysis_refuses(self):
        for label, outputs, entry, message in (
            ("old field lowCutHz", {"lowCutHz": 20}, None, "'lowCutHz' was unexpected"),
            ("old field highCutHz", {"highCutHz": 500}, None, "'highCutHz' was unexpected"),
            ("unknown field", {"analysis": {"reverb": 1}}, None, "'reverb' was unexpected"),
            ("too high", {"analysis": {"envelope": {"attackMs": 51}}}, None, "envelope/attackMs"),
            ("above 0 dB", {"analysis": {"gate": {"thresholdDb": 1}}}, None, "gate/thresholdDb"),
            ("ratio below 1", {"analysis": {"compressor": {"ratio": 0.5}}}, None, "compressor/ratio"),
            ("text for true/false", {"analysis": {"emphasis": {"enabled": "yes"}}}, None, "emphasis/enabled"),
            ("range with one value", {"analysis": {"frequency": {"analysisBandHz": [20]}}}, None, "analysisBandHz"),
            ("range with three values", {"analysis": {"frequency": {"tactileRangeHz": [40, 100, 320]}}}, None, "tactileRangeHz"),
            ("in a mapping entry", None, {"curve": {"gamma": 9}}, "mapping/1/analysis/curve/gamma"),
            ("band reversed", {"analysis": {"frequency": {"analysisBandHz": [8000, 20]}}}, None, "min (8000) must be lower than max (20)"),
            ("tactile range reversed", {"analysis": {"frequency": {"tactileRangeHz": [320, 40]}}}, None, "min (320) must be lower than max (40)"),
            ("min equals max", {"analysis": {"frequency": {"tactileRangeHz": [100, 100]}}}, None, "min (100) must be lower than max (100)"),
            ("reversed band hides the crossover warning", {"analysis": {"frequency": {"analysisBandHz": [8000, 20], "crossoverHz": 100}}}, None, "min (8000) must be lower"),
        ):
            with self.subTest(label):
                self.analysis_mod(outputs, entry)
                self.check(errors=[message])

    def test_crossover_outside_the_band_is_a_warning(self):
        for label, frequency, entry, message in (
            ("set here", {"analysisBandHz": [200, 8000], "crossoverHz": 150}, None, "crossoverHz 150 is outside analysisBandHz [200, 8000], so the low band"),
            ("default", {"analysisBandHz": [200, 8000]}, None, "crossoverHz 120 (not set here, so inherited)"),
            ("high frequencies only", {"analysisBandHz": [500, 8000]}, None, "so the low band carries no signal"),
            ("in a mapping entry", {"analysisBandHz": [20, 300]}, {"frequency": {"crossoverHz": 350}}, "mapping/1/analysis/frequency: crossoverHz 350 is outside analysisBandHz [20, 300], so the high band"),
        ):
            with self.subTest(label):
                self.analysis_mod({"analysis": {"frequency": frequency}}, entry)
                self.check(warnings=[message])


if __name__ == "__main__":
    unittest.main()
