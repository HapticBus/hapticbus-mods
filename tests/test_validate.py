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


HEADER = "bytes\thash\tcategory\tname\n"
SOUNDS = HEADER + "100\t00000000000000aa\tsfx\thit\n200\t00000000000000aa\tui\tclick\n"
ROW = "300\t00000000000000bb\tsfx\tshot\n"  # a third good line; the cases below break it in one way each

# Lists that the validator and the host app must both accept.
GOOD_LISTS = {
    "two sounds sharing a hash": SOUNDS,
    "no newline at the end": SOUNDS.rstrip("\n"),
    "Windows line endings": SOUNDS.replace("\n", "\r\n"),
    "largest size": SOUNDS + ROW.replace("300", "4294967295"),
    "leading zero": SOUNDS + ROW.replace("300", "0300"),
    "longest name": SOUNDS + ROW.replace("shot", "x" * 128),
    "name in another language": SOUNDS + ROW.replace("shot", "撃つ 音"),
    "category that is not sent": SOUNDS + ROW.replace("sfx", "voice"),
    "voice without speech": SOUNDS + ROW.replace("sfx", "vocal"),
}
# Lists that both must refuse: {what: (list, part of the message)}
BAD_LISTS = {
    "empty file": ("", "The first line must be exactly"),
    "list for the adapter": ("# hapticbus-sounds 1\n100\t00000000000000aa\t0\tx\n", "The first line must be exactly"),
    "spaces instead of tabs": (SOUNDS.replace("\t", " "), "The first line must be exactly"),
    "byte order mark": ("\ufeff" + SOUNDS, "without BOM"),
    "no sounds": (HEADER, "The list is empty"),
    "not UTF-8": (SOUNDS.encode() + b"300\t00000000000000bb\tsfx\t\xff\n", "Not valid UTF-8"),
    "too large": (SOUNDS + "x" * (5 * 1024 * 1024), "Larger than 5 MB"),
    "missing column": (SOUNDS + "300\t00000000000000bb\tsfx\n", "line 4: expected 4 tab-separated columns, found 3"),
    "extra column": (SOUNDS + ROW.replace("\n", "\tx\n"), "line 4: expected 4 tab-separated columns, found 5"),
    "empty line": (SOUNDS + "\n" + ROW, "line 4: expected 4 tab-separated columns, found 1"),
    "size 0": (SOUNDS + ROW.replace("300", "0"), "line 4: bytes must be"),
    "size too large": (SOUNDS + ROW.replace("300", "4294967296"), "line 4: bytes must be"),
    "negative size": (SOUNDS + ROW.replace("300", "-300"), "line 4: bytes must be"),
    "size with a decimal point": (SOUNDS + ROW.replace("300", "300.0"), "line 4: bytes must be"),
    "size in full-width digits": (SOUNDS + ROW.replace("300", "３００"), "line 4: bytes must be"),
    "hash in capitals": (SOUNDS + ROW.replace("bb", "BB"), "line 4: hash must be"),
    "hash too short": (SOUNDS + ROW.replace("bb", "b"), "line 4: hash must be"),
    "no fingerprint": (SOUNDS + ROW.replace("00000000000000bb", "cbf29ce484222325"), "line 4: hash cbf29ce484222325 means"),
    "unknown category": (SOUNDS + ROW.replace("sfx", "loud"), "line 4: unknown category 'loud'"),
    "no name": (SOUNDS + ROW.replace("shot", ""), "line 4: name must have 1 to 128"),
    "name too long": (SOUNDS + ROW.replace("shot", "x" * 129), "line 4: name must have 1 to 128"),
    "control character in name": (SOUNDS + ROW.replace("shot", "sh\x07ot"), "line 4: name must not contain control"),
    "same sound twice": (SOUNDS + "100\t00000000000000aa\tui\tother\n", "line 4: same bytes and hash as line 2"),
}

FULL_LIST = (REPO / "mods" / "_examples" / "example-soundlist" / "sounds.tsv").read_bytes()


def as_bytes(text):
    return text if isinstance(text, bytes) else text.encode("utf-8")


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
        for folder in sorted((REPO / "mods" / "_examples").iterdir()):
            with self.subTest(folder.name):
                files = {f.name: f.read_bytes() for f in folder.iterdir() if f.name != "mod.json"}
                self.add_mod(example(folder.name), files=files)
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

    # ---- sound-list mods --------------------------------------------------

    def sound_list_mod(self, tsv=SOUNDS, send=("sfx", "ui"), **changes):
        """The sound-list example with another list. tsv=None leaves the file out, send=None the field; changing a part to None removes it."""
        data = example("example-soundlist")
        data["sounds"].pop("send", None)
        if send is not None:
            data["sounds"]["send"] = list(send)
        for key, value in changes.items():
            data.pop(key, None)
            if value is not None:
                data[key] = value
        self.add_mod(data, files={} if tsv is None else {"sounds.tsv": as_bytes(tsv)})

    def test_sound_list_accepts(self):
        for label, sounds in GOOD_LISTS.items():
            with self.subTest(label):
                self.sound_list_mod(sounds)
                self.check()

    def test_sound_list_refuses(self):
        for label, (sounds, message) in BAD_LISTS.items():
            with self.subTest(label):
                self.sound_list_mod(sounds)
                self.check(errors=[message])

    def test_sound_list_reports_only_the_first_problems(self):
        self.sound_list_mod(HEADER + "broken\n" * 25)
        self.check(errors=[f"line {n}: " for n in range(2, 22)] + ["5 more lines with errors"])

    def test_sound_list_file_must_exist(self):
        self.sound_list_mod(None)
        self.check(errors=["A sound-list mod needs a sounds.tsv"])

    def test_sound_list_file_only_in_sound_list_mods(self):
        self.add_mod(example("example-lv1"), files={"sounds.tsv": as_bytes(SOUNDS)})
        self.check(errors=["sounds.tsv is only allowed in a sound-list mod"])

    def test_sounds_or_routing(self):
        routing = example("example-lv1")["routing"]
        sounds = {"file": "sounds.tsv", "send": ["sfx"]}
        no_adapter = {"type": "other", "loader": "proxy-dll"}
        for label, changes, errors in (
            ("sounds missing", {"sounds": None}, ["'sounds' is a required property", "only allowed in a sound-list mod"]),
            ("routing as well", {"routing": routing}, ["routing: not allowed in this kind of mod"]),
            ("level 2", {"level": 2, "mapping": example("example-lv2")["mapping"]}, ["level: 1 was expected"]),
            ("unknown adapter", {"engine": {**no_adapter, "adapter": "mine"}, "sounds": None, "routing": routing},
             ["'mine' is not one of", "only allowed in a sound-list mod"]),
            ("no adapter", {"engine": no_adapter}, ["'routing' is a required property", "sounds: not allowed in this kind of mod"]),
            ("another file name", {"sounds": {**sounds, "file": "../sounds.tsv"}}, ["'sounds.tsv' was expected"]),
            ("nothing to send", {"sounds": {**sounds, "send": []}}, ["sounds/send"]),
            ("category twice", {"sounds": {**sounds, "send": ["sfx", "sfx"]}}, ["sounds/send"]),
            ("unknown category", {"sounds": {**sounds, "send": ["loud"]}}, ["'loud' is not one of"]),
        ):
            with self.subTest(label):
                self.sound_list_mod(**changes)
                self.check(errors=errors)

    def test_routing_is_required_otherwise(self):
        data = example("example-lv1")
        del data["routing"]
        self.add_mod(data)
        self.check(errors=["'routing' is a required property"])

    def test_send_is_optional(self):
        for label, category in (("sound effects and interface", "ui"), ("sound effects and voices", "vocal"), ("speech is not sent", "voice")):
            with self.subTest(label):
                self.sound_list_mod(SOUNDS.replace("\tui\t", f"\t{category}\t"), send=None)
                self.check()
        with self.subTest("only voices without speech"):
            self.sound_list_mod(HEADER + ROW.replace("sfx", "vocal"), send=None)
            self.check()
        with self.subTest("nothing is sent"):
            self.sound_list_mod(HEADER + ROW.replace("sfx", "ui"), send=None)
            self.check(warnings=["No sound is sent: without sounds.send, only sfx and vocal are"])

    def test_default_of_send(self):
        schema = json.loads((REPO / "schema" / "mod.schema.json").read_text(encoding="utf-8"))
        default = schema["properties"]["sounds"]["properties"]["send"]["default"]
        self.assertEqual(default, ["sfx", "vocal"])
        self.sound_list_mod(SOUNDS.replace("\tui\t", "\tvocal\t"), send=default)  # writing it out is allowed, and changes nothing
        self.check()

    def test_sound_list_warnings(self):
        self.sound_list_mod(send=["sfx", "vocal"])
        self.check(warnings=["sounds.send lists 'vocal', but no sound has that category"])
        self.sound_list_mod(SOUNDS + ROW.replace("sfx", "voice"), send=["sfx", "voice"])
        self.check(warnings=["sounds.send includes 'voice'"])
        self.sound_list_mod(send=["sfx", "ambience"])
        self.check(warnings=["sounds.send lists 'ambience', but no sound has that category"])
        self.sound_list_mod(SOUNDS + ROW.replace("sfx", "music"), send=["sfx", "music"])
        self.check(warnings=["sounds.send includes 'music'"])
        self.sound_list_mod(mapping=example("example-lv2")["mapping"])
        self.check(warnings=["mapping has no effect in a sound-list mod yet"])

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

    # ---- outputs.blend ----------------------------------------------------

    def test_blend_accepts(self):
        for label, blend in (
            ("empty", {}),
            ("only a mode", {"mode": "max"}),
            ("lowest values", {"mode": "mix", "nativeGain": 0.01, "audioGain": 0, "duckDb": 0}),
            ("highest values", {"mode": "mix", "nativeGain": 4, "audioGain": 4, "duckDb": 24}),
        ):
            for kind in ("example-lv1", "example-lv2", "example-soundlist"):
                with self.subTest(label, kind=kind):
                    data = example(kind)
                    data.setdefault("outputs", {})["blend"] = blend
                    self.add_mod(data, files={"sounds.tsv": FULL_LIST} if kind == "example-soundlist" else None)
                    self.check()

    def test_blend_warns_when_a_layer_is_switched_off(self):
        for label, blend, messages in (
            ("audio only", {"mode": "audioOnly"}, ["with mode 'audioOnly', the game's own rumble is lost"]),
            ("native gain 0", {"nativeGain": 0}, ["with nativeGain 0, the game's own rumble is lost"]),
            ("native gain 0.0", {"mode": "max", "nativeGain": 0.0}, ["with nativeGain 0, the game's own rumble is lost"]),
            ("native only", {"mode": "nativeOnly"}, ["with mode 'nativeOnly', the mod's sound effects give no haptics"]),
            ("nothing left", {"mode": "nativeOnly", "nativeGain": 0}, ["with nativeGain 0", "with mode 'nativeOnly'"]),
        ):
            with self.subTest(label):
                data = example("example-lv1")
                data["outputs"] = {"blend": blend}
                self.add_mod(data)
                self.check(warnings=messages)

    def test_blend_refuses(self):
        for label, blend, message in (
            ("unknown mode", {"mode": "replace"}, "outputs/blend/mode: 'replace' is not one of"),
            ("mode in capitals", {"mode": "Mix"}, "outputs/blend/mode"),
            ("negative gain", {"nativeGain": -0.1}, "outputs/blend/nativeGain"),
            ("gain too high", {"audioGain": 4.1}, "outputs/blend/audioGain"),
            ("negative ducking", {"duckDb": -6}, "outputs/blend/duckDb"),
            ("too much ducking", {"duckDb": 25}, "outputs/blend/duckDb"),
            ("text for a number", {"duckDb": "6"}, "outputs/blend/duckDb"),
            ("unknown field", {"gain": 1}, "'gain' was unexpected"),
            ("not an object", "mix", "outputs/blend"),
        ):
            with self.subTest(label):
                data = example("example-lv1")
                data["outputs"] = {"blend": blend}
                self.add_mod(data)
                self.check(errors=[message])

    def test_blend_is_not_a_mapping_setting(self):
        data = example("example-lv2")
        data["mapping"][0]["blend"] = {"mode": "max"}
        self.add_mod(data)
        self.check(errors=["'blend' was unexpected"])


if __name__ == "__main__":
    unittest.main()
