#!/usr/bin/env python3
"""Tests for scripts/validate.py: mods that must pass and mods that must be refused.

Usage: python -m unittest discover -s tests
Every case is built in a temporary folder from the example mods, so no broken mod
and no forbidden file is ever stored in this repository.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import validate  # noqa: E402

EXAMPLES = REPO / "mods" / "_examples"

# One good list for each kind of adapter. The cases below break it in one way each.
SOUNDS_HEAD = "# hapticbus xaudio2-soundlist 1\nbytes\thash\tcategory\tname\n"
SOUNDS = SOUNDS_HEAD + "100\t00000000000000aa\tsfx\thit\n200\t00000000000000aa\tui\tclick\n"
ROW = "300\t00000000000000bb\tsfx\tshot\n"  # would be line 5
CUES_HEAD = "# hapticbus cri-cuelist 1\nsheet\tid\tindex\tcategory\tname\n"
CUES = CUES_HEAD + "SE\t7\t2\tsfx\tdoor\nSE\t8\t3\tfootstep\tstep\nMenu\t007\t2\tui\tdoor\n"
CRI = "# hapticbus cri-routing 1\n# a remark\nfinalise\tCRIWARE0123ABCD\n\nbus\tB1\tsfx\tB2\tOut\nbus\tB3\tfootstep\n" \
      "sound\tSE\t*_STEP_*\tloop\tambience\nmute\tB1\tTALK*\n"
WWISE = "# hapticbus wwise-routing 1\nlibrary\tgame.exe\nengine\twwise-2016.2\nbus\tSFX\tsfx\t599508334\tMain Bus\nbus\t12\tambience\tMain Bus\n"
SCREAM = "# hapticbus scream-nca-routing 1\ngroup\t0\tsfx\ngroup\t2\tnamed\nstem\ttalk\tnever\nstem\tshout\tvocal\n"
CLIPS = "# hapticbus unity-clips 1\nrumble\tXInputInterface64.dll\tXInputGamePadSetState\nclip\tdoor 01\tsfx\nskip\tstep-voice*\nclip\tstep-*\tfootstep\n"

NOT_LISTED = "must not be listed"

# {adapter: (good list, {what: another good list}, {what: (bad list, part of the message)})}
LISTS = {
    "xaudio2-soundlist": (SOUNDS, {
        "two sounds sharing a hash": SOUNDS,
        "remarks and empty lines": SOUNDS_HEAD.replace("bytes", "# a remark\n\nbytes") + "\n# another\t撃\n" + ROW,
        "no line break at the end": SOUNDS.rstrip("\n"),
        "Windows line endings": SOUNDS.replace("\n", "\r\n"),
        "largest size": SOUNDS + ROW.replace("300", "4294967295"),
        "leading zero": SOUNDS + ROW.replace("300", "0300"),
        "longest name": SOUNDS + ROW.replace("shot", "x" * 128),
        "name in another language": SOUNDS + ROW.replace("shot", "撃つ 音"),
        "name with many bytes": SOUNDS + ROW.replace("shot", "音" * 128),
        **{f"category {c}": SOUNDS + ROW.replace("sfx", c) for c in ("sfx", "vocal", "footstep", "ui", "ambience", "other")},
    }, {
        "empty file": ("", "The first line must be exactly: # hapticbus xaudio2-soundlist 1"),
        "the format before": (SOUNDS_HEAD.split("\n", 1)[1] + ROW, "The first line must be exactly"),
        "list for the DLL": ("# hapticbus-sounds 1\n100\t00000000000000aa\t0\tx\n", "The first line must be exactly"),
        "list for another adapter": (SOUNDS.replace("xaudio2-", "fmod-"), "This list is for fmod-soundlist, but engine.adapter in mod.json is xaudio2-soundlist"),
        "another version": (SOUNDS.replace("soundlist 1", "soundlist 2"), "The first line must be exactly"),
        "byte order mark": ("\ufeff" + SOUNDS, "without BOM"),
        "no columns": (SOUNDS_HEAD.split("\n")[0], "The list is empty"),
        "no sounds": (SOUNDS_HEAD, "The list is empty"),
        "no names of columns": (SOUNDS_HEAD.split("\n")[0] + "\n" + ROW, "line 2: must be exactly the names of the columns"),
        "columns in another order": (SOUNDS.replace("bytes\thash", "hash\tbytes"), "line 2: must be exactly the names of the columns"),
        "unknown column": (SOUNDS.replace("name\n", "name\tside\n").replace("hit\n", "hit\tleft\n"), "line 2: must be exactly the names of the columns"),
        "spaces instead of tabs": (SOUNDS.replace("\t", " "), "line 2: must be exactly the names of the columns"),
        "not UTF-8": (SOUNDS.encode() + b"300\t00000000000000bb\tsfx\t\xff\n", "Not valid UTF-8"),
        "too large": (SOUNDS + "#" * (5 * 1024 * 1024), "Larger than 5 MB"),
        "missing column": (SOUNDS + "300\t00000000000000bb\tsfx\n", "line 5: expected 4 tab-separated columns, found 3"),
        "extra column": (SOUNDS + ROW.replace("\n", "\tx\n"), "line 5: expected 4 tab-separated columns, found 5"),
        "size 0": (SOUNDS + ROW.replace("300", "0"), "line 5: bytes must be"),
        "size too large": (SOUNDS + ROW.replace("300", "4294967296"), "line 5: bytes must be"),
        "size far too large": (SOUNDS + ROW.replace("300", "9" * 400), "line 5: bytes must be"),
        "size with too many zeros": (SOUNDS + ROW.replace("300", "0" * 510 + "300"), "line 5: bytes is longer than 512 bytes"),
        "negative size": (SOUNDS + ROW.replace("300", "-300"), "line 5: bytes must be"),
        "size with a decimal point": (SOUNDS + ROW.replace("300", "300.0"), "line 5: bytes must be"),
        "size in full-width digits": (SOUNDS + ROW.replace("300", "３００"), "line 5: bytes must be"),
        "hash in capitals": (SOUNDS + ROW.replace("bb", "BB"), "line 5: hash must be"),
        "hash too short": (SOUNDS + ROW.replace("bb", "b"), "line 5: hash must be"),
        "no fingerprint": (SOUNDS + ROW.replace("00000000000000bb", "cbf29ce484222325"), "line 5: hash cbf29ce484222325 means"),
        "music": (SOUNDS + ROW.replace("sfx", "music"), "line 5: 'music' " + NOT_LISTED),
        "speech": (SOUNDS + ROW.replace("sfx", "voice"), "line 5: 'voice' " + NOT_LISTED),
        "unknown category": (SOUNDS + ROW.replace("sfx", "loud"), "line 5: unknown category 'loud'"),
        "number as category": (SOUNDS + ROW.replace("sfx", "0"), "line 5: unknown category '0'"),
        "no name": (SOUNDS + ROW.replace("shot", ""), "line 5: name is empty"),
        "name too long": (SOUNDS + ROW.replace("shot", "x" * 129), "line 5: name must have 1 to 128"),
        "control character in a name": (SOUNDS + ROW.replace("shot", "sh\x07ot"), "line 5: name must not contain control"),
        "control character in a remark": (SOUNDS + "# \x00\n", "line 5: must not contain control"),
        "same sound twice": (SOUNDS + "0100\t00000000000000aa\tui\tother\n", "line 5: same bytes and hash as line 3"),
    }),
    "cri-cuelist": (CUES, {
        "longest and largest": CUES_HEAD + f"{'s' * 100}\t999999999\t65535\tsfx\t{'n' * 128}\n",
        "nothing but zeros": CUES + "SE\t0\t0\tsfx\tx\n",
        "remarks": CUES + "# a remark\n",
    }, {
        "list for the DLL": ("# hapticbus-cues 1\n", "The first line must be exactly"),
        "columns of the other lists": (CUES.replace("sheet\tid\tindex\tcategory", "bytes\thash\tcategory"), "tabs in between: sheet, id, index, category, name"),
        "nothing listed": (CUES_HEAD, "The list is empty"),
        "speech": (CUES + "SE\t9\t9\tvoice\tx\n", "line 6: 'voice' " + NOT_LISTED),
        "unknown category": (CUES + "SE\t9\t9\tsounds\tx\n", "line 6: unknown category"),
        "number twice": (CUES + "SE\t7\t9\tsfx\tx\n", "line 6: in this sheet, the id is the same as in line 3"),
        "number twice, written in another way": (CUES + "SE\t007\t9\tsfx\tx\n", "line 6: in this sheet, the id is the same as in line 3"),
        "place twice": (CUES + "SE\t9\t2\tsfx\tx\n", "line 6: in this sheet, the index is the same as in line 3"),
        "name twice": (CUES + "SE\t9\t9\tsfx\tstep\n", "line 6: in this sheet, the name is the same as in line 4"),
        "missing column": (CUES + "SE\t9\t9\tsfx\n", "line 6: expected 5 tab-separated columns, found 4"),
        "no sheet": (CUES + "\t9\t9\tsfx\tx\n", "line 6: sheet is empty"),
        "negative number": (CUES + "SE\t-1\t9\tsfx\tx\n", "line 6: id must be"),
        "number too large": (CUES + "SE\t1000000000\t9\tsfx\tx\n", "line 6: id must be"),
        "number with too many zeros": (CUES + "SE\t0000000009\t9\tsfx\tx\n", "line 6: id must be"),
        "place too large": (CUES + "SE\t9\t65536\tsfx\tx\n", "line 6: index must be"),
        "sheet too long": (CUES + f"{'s' * 101}\t9\t9\tsfx\tx\n", "line 6: sheet must not be longer than 100 bytes"),
        "name too long in bytes": (CUES + f"SE\t9\t9\tsfx\t{'音' * 43}\n", "line 6: name is longer than 128 bytes"),
        "too large": (CUES + "#" * (4 * 1024 * 1024), "Larger than 4 MB"),
    }),
    "cri-routing": (CRI, {
        "Windows line endings": CRI.replace("\n", "\r\n"),
        "most buses": CRI + "".join(f"bus\tX{i}\tsfx\n" for i in range(30)),
        "most further buses": CRI + "bus\tX\tsfx" + "\tY" * 8 + "\n",
    }, {
        "list for the DLL": (CRI.replace("# hapticbus cri-routing 1", "# hapticbus-routing 1"), "The first line must be exactly"),
        "only a first line": ("# hapticbus cri-routing 1\n", ("no 'finalise' line", "no 'bus' line", "no 'sound' line")),
        "lines of another adapter": (WWISE.replace("wwise-routing", "cri-routing"), ("line 2: unknown line 'library'", "line 3: unknown line 'engine'")),
        "music": (CRI + "bus\tBGM\tmusic\n", "line 9: 'music' " + NOT_LISTED),
        "speech": (CRI + "sound\tVOICE\t*\tany\tvoice\n", "line 9: 'voice' " + NOT_LISTED),
        "bus twice": (CRI + "bus\tB1\tsfx\n", "line 9: same bus as line 5"),
        "another function": (CRI.replace("CRIWARE0123ABCD", "criAtomEx_Initialize"), "line 3: the function must be"),
        "function in small letters": (CRI.replace("CRIWARE0123ABCD", "CRIWARE0123abcd"), "line 3: the function must be"),
        "two functions": (CRI + "finalise\tCRIWARE0123ABCD\n", "line 9: more than 1 'finalise' line"),
        "no sound": (CRI.replace("sound\tSE\t*_STEP_*\tloop\tambience\n", ""), "There is no 'sound' line"),
        "other word than loop or any": (CRI + "sound\tSE\tx\tonce\tsfx\n", "line 9: the fourth column must be loop or any"),
        "muting an unknown bus": (CRI + "mute\tB9\tx\n", "line 9: the bus must have a 'bus' line"),
        "too many stars": (CRI + "sound\tSE\t*a*a*a*a*\tany\tsfx\n", "line 9: a name may contain * at most four times"),
        "too many stars when muting": (CRI + "mute\tB1\t*a*a*a*a*\n", "line 9: a name may contain * at most four times"),
        "empty column": (CRI + "bus\tB9\tsfx\t\n", "line 9: column 4 is empty"),
        "missing column": (CRI + "sound\tSE\t*\tsfx\n", "line 9: a 'sound' line must look like this"),
        "too many further buses": (CRI + "bus\tX\tsfx" + "\tY" * 9 + "\n", "line 9: a 'bus' line must look like this"),
        "too many buses": (CRI + "".join(f"bus\tX{i}\tsfx\n" for i in range(31)), "line 39: more than 32 'bus' lines"),
        "too many sounds": (CRI + "sound\tSE\tx\tany\tsfx\n" * 256, "line 264: more than 256 'sound' lines"),
        "too many mutes": (CRI + "mute\tB1\tx\n" * 64, "line 72: more than 64 'mute' lines"),
        "column too long": (CRI + f"bus\t{'x' * 101}\tsfx\n", "line 9: column 2 is longer than 100 bytes"),
        "too large": (CRI + "#" * (60 * 1024), "Larger than 60 KB"),
    }),
    "wwise-routing": (WWISE, {
        "a slot, and the name in other letters": WWISE + "slot\tsfx\t2\n",
        "program in other letters": WWISE.replace("game.exe", "GAME.exe"),
        "most buses": WWISE + "".join(f"bus\t{i}\tsfx\n" for i in range(101, 131)),
        "most different buses": WWISE + "".join(f"bus\t{i}\tsfx\t{100 + i}\n" for i in range(101, 119)),
    }, {
        "another program": (WWISE.replace("game.exe", "kernel32.dll"), "line 2: the program must be one of game.executables"),
        "two programs": (WWISE + "library\tgame.exe\n", "line 6: more than 1 'library' line"),
        "unknown version": (WWISE.replace("2016.2", "2019.2"), "line 3: the only version so far is wwise-2016.2"),
        "no version": (WWISE.replace("engine\twwise-2016.2\n", ""), "There is no 'engine' line"),
        "no buses": (WWISE.split("bus\t")[0], "There is no 'bus' line"),
        "music": (WWISE + "bus\tBGM\tmusic\n", "line 6: 'music' " + NOT_LISTED),
        "bus twice": (WWISE + "bus\tsfx\tui\n", "line 6: same bus as line 4"),
        "bus twice, by its number": (WWISE + "bus\t393239870\tui\n", "line 6: same bus as line 4"),
        "bus that another one passes through": (WWISE + "bus\t599508334\tsfx\n", "line 4: sounds pass through the bus of line 6"),
        "bus that comes after itself": (WWISE + "bus\tX\tsfx\tx\n", "line 6: a bus is there twice in this line"),
        "further bus twice": (WWISE + "bus\tX\tsfx\t7\t7\n", "line 6: a bus is there twice in this line"),
        "number too large": (WWISE + "bus\t4294967296\tsfx\n", "line 6: the number of a bus must be"),
        "number with a zero in front": (WWISE + "bus\t07\tsfx\n", "line 6: a bus is written as"),
        "number 0": (WWISE + "bus\t0\tsfx\n", "line 6: a bus is written as"),
        "name with other characters": (WWISE + "bus\tB-1\tsfx\n", "line 6: a bus is written as"),
        "slot that there is not": (WWISE + "slot\tSFX\t4\n", "line 6: the slot must be 0, 1, 2 or 3"),
        "slot of an unknown bus": (WWISE + "slot\tX\t1\n", "line 6: the bus must have a 'bus' line"),
        "two slots for a bus": (WWISE + "slot\tSFX\t1\nslot\tSFX\t2\n", "line 7: same bus as line 6"),
        "too many buses": (WWISE + "".join(f"bus\t{i}\tsfx\n" for i in range(101, 132)), "line 36: more than 32 'bus' lines"),
        "too large": (WWISE + "#" * (60 * 1024), "Larger than 60 KB"),
        "too many different buses": (WWISE + "".join(f"bus\t{i}\tsfx\t{100 + i}\n" for i in range(101, 120)), "42 different buses; at most 40"),
    }),
    "scream-nca-routing": (SCREAM, {
        "taking over the rumble": SCREAM + "rumble\thold\n",
        "highest group": SCREAM + "group\t63\tsfx\n",
        "longest stem": SCREAM + f"stem\t{'a' * 60}\tsfx\n",
        "only groups are sent": SCREAM.replace("vocal", "never"),
        "only stems are sent": SCREAM.replace("group\t0\tsfx", "group\t0\tnamed"),
    }, {
        "no groups": (SCREAM.replace("group\t0\tsfx\ngroup\t2\tnamed\n", ""), "There is no 'group' line"),
        "no stems": ("# hapticbus scream-nca-routing 1\ngroup\t0\tsfx\n", "There is no 'stem' line"),
        "nothing is sent": (SCREAM.replace("vocal", "never").replace("group\t0\tsfx", "group\t0\tnamed"), "No sound is sent"),
        "speech": (SCREAM + "stem\ttalk-npc\tvoice\n", "line 6: 'voice' " + NOT_LISTED),
        "music in a group": (SCREAM + "group\t1\tmusic\n", "line 6: 'music' " + NOT_LISTED),
        "group twice": (SCREAM + "group\t0\tui\n", "line 6: same group as line 2"),
        "stem twice": (SCREAM + "stem\ttalk\tvocal\n", "line 6: same stem as line 4"),
        "group too high": (SCREAM + "group\t64\tsfx\n", "line 6: the group must be a number from 0 to 63"),
        "group with a zero in front": (SCREAM + "group\t04\tsfx\n", "line 6: the group must be a number from 0 to 63"),
        "word of the other line": (SCREAM + "stem\tx\tnamed\n", "line 6: unknown category 'named'"),
        "sign of the DLL": (SCREAM + "stem\tx\t-\n", "line 6: unknown category '-'"),
        "stem with capitals": (SCREAM + "stem\tTalk\tsfx\n", "line 6: a stem is"),
        "stem with a star": (SCREAM + "stem\ttalk*\tsfx\n", "line 6: a stem is"),
        "stem too long": (SCREAM + f"stem\t{'a' * 61}\tsfx\n", "line 6: a stem is"),
        "too many stems": (SCREAM + "".join(f"stem\tx{i}\tsfx\n" for i in range(159)), "line 164: more than 160 'stem' lines"),
        "another word for the rumble": (SCREAM + "rumble\trecord\n", "line 6: the second column must be hold"),
        "too large": (SCREAM + "#" * (60 * 1024), "Larger than 60 KB"),
        "rumble twice": (SCREAM + "rumble\thold\nrumble\thold\n", "line 7: more than 1 'rumble' line"),
    }),
    "unity-clips": (CLIPS, {
        "a skip line above the wide line": CLIPS + "skip\tmenu-talk\nclip\tmenu-*\tui\n",
        "skip lines that only look covered": CLIPS + "skip\tmystep-a\nclip\ta*b*c\tsfx\nskip\taxc\nskip\taxbx\nclip\tdoor*oor\tsfx\nskip\tdoor\n",
        "most stars": CLIPS + "clip\t*a*b*c*\tsfx\n",
        "longest name": CLIPS + f"clip\t{'a' * 200}\tsfx\n",
    }, {
        "nothing to send": ("# hapticbus unity-clips 1\nskip\ta\n", "There is no 'clip' line"),
        "music": (CLIPS + "clip\ttheme\tmusic\n", "line 6: 'music' " + NOT_LISTED),
        "speech": (CLIPS + "clip\thello\tvoice\n", "line 6: 'voice' " + NOT_LISTED),
        "no category": (CLIPS + "clip\tx\n", "line 6: a 'clip' line must look like this"),
        "category for what is not sent": (CLIPS + "skip\tx\tsfx\n", "line 6: a 'skip' line must look like this"),
        "name twice": (CLIPS + "clip\tdoor 01\tui\n", "line 6: same name as line 3"),
        "name twice, in other letters": (CLIPS + "skip\tDoor 01\n", "line 6: same name as line 3"),
        "too many stars": (CLIPS + "clip\t*a*a*a*a*\tsfx\n", "line 6: a name may contain * at most four times"),
        "too many stars in a skip line": (CLIPS + "skip\t*a*a*a*a*\n", "line 6: a name may contain * at most four times"),
        "name too long": (CLIPS + f"clip\t{'a' * 201}\tsfx\n", "line 6: column 2 is longer than 200 bytes"),
        "skip line that comes too late": (CLIPS + "skip\tSTEP-talk\n", "line 6: this 'skip' line keeps nothing out, because line 5"),
        "the same with a star": (CLIPS + "skip\tstep-t*\n", "line 6: this 'skip' line keeps nothing out, because line 5"),
        "the same with stars in the middle": (CLIPS + "clip\ta*b*c\tsfx\nskip\taxxbyyc\n", "line 7: this 'skip' line keeps nothing out, because line 6"),
        "function of another library": (CLIPS.replace("XInputInterface64.dll", "kernel32.dll"), "line 2: the only function so far"),
        "another function": (CLIPS.replace("SetState", "GetState"), "line 2: the only function so far"),
        "name that the DLL has for it": (CLIPS.replace("rumble\t", "switch-pro\t"), "line 2: unknown line 'switch-pro'"),
        "two functions": (CLIPS + CLIPS.split("\n")[1] + "\n", "line 6: more than 1 'rumble' line"),
        "too many skip lines": (CLIPS + "".join(f"skip\tx{i}\n" for i in range(1000)), "line 1005: more than 1000 'skip' lines"),
        "too large": (CLIPS + "#" * (500 * 1024), "Larger than 500 KB"),
    }),
}


def as_bytes(text):
    return text if isinstance(text, bytes) else text.encode("utf-8")


def example(name="example-soundlist", mod_id="case"):
    data = json.loads((EXAMPLES / name / "mod.json").read_text(encoding="utf-8"))
    data["id"] = mod_id
    return data


class ValidatorTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="hapticbus-test-"))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "schema").mkdir()
        shutil.copy(REPO / "schema" / "mod.schema.json", self.root / "schema")

    def add_mod(self, data, folder="case", files=None):
        """Replace mods/<folder> with this mod. files: {name: content} to put next to mod.json; without them, a good list."""
        path = self.root / "mods" / folder
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True)
        (path / "mod.json").write_bytes(as_bytes(data if isinstance(data, (str, bytes)) else json.dumps(data, ensure_ascii=False)))
        for name, content in ({"sounds.tsv": SOUNDS} if files is None else files).items():
            (path / name).write_bytes(as_bytes(content))

    def list_mod(self, adapter, content):
        data = example()
        data["game"]["executables"] = ["Game.exe"]
        data["engine"] = {"adapter": adapter}
        self.add_mod(data, files={validate.ADAPTERS[adapter][0]: content})

    def check(self, errors=(), warnings=(), others=False):
        """Run the validator. Each text must match one message, and unless others is set, there must be no other messages."""
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), mock.patch.object(validate, "IN_CI", False):
            code = validate.main([str(self.root)])
        printed = printed.getvalue()
        for label, expected in (("[ERROR]", errors), ("[WARNING]", warnings)):
            found = [line for line in printed.splitlines() if line.startswith(label)]
            if not others:
                self.assertEqual(len(found), len(expected), printed)
            for text in expected:
                self.assertTrue(any(text in line for line in found), f"{text!r} not in:\n{printed}")
        self.assertEqual(code, 1 if errors else 0, printed)

    def test_from_the_command_line(self):
        for label, category, in_ci, code, message in (
            ("good", "sfx", None, 0, "1 mod(s) checked, 0 error(s), 0 warning(s)."),
            ("bad", "voice", None, 1, "[ERROR] mods/case/sounds.tsv: line 5: 'voice' must not be listed"),
            ("bad, in GitHub Actions", "voice", "true", 1, "::error file=mods/case/sounds.tsv::line 5: 'voice' must not be listed"),
        ):
            with self.subTest(label):
                self.add_mod(example(), files={"sounds.tsv": SOUNDS + ROW.replace("sfx", category)})
                env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
                env.update({"PYTHONUTF8": "1"}, **({"GITHUB_ACTIONS": in_ci} if in_ci else {}))
                run = subprocess.run([sys.executable, str(REPO / "scripts" / "validate.py"), str(self.root)],
                                     capture_output=True, text=True, encoding="utf-8", env=env)
                self.assertEqual((run.returncode, run.stderr), (code, ""), run.stdout)
                self.assertIn(message, run.stdout)

    # ---- repository rules -------------------------------------------------

    def test_examples_are_valid(self):
        for folder in sorted(EXAMPLES.iterdir()):
            with self.subTest(folder.name):
                self.add_mod(example(folder.name), files={f.name: f.read_bytes() for f in folder.iterdir() if f.name != "mod.json"})
                self.check()

    def test_there_is_an_example_of_every_list(self):
        used = {validate.ADAPTERS[example(folder.name)["engine"]["adapter"]][2] for folder in EXAMPLES.iterdir()}
        self.assertLessEqual({validate.SoundList, validate.CueList, validate.ClipList}, used)
        self.assertTrue(any(issubclass(kind, validate.Lines) and kind is not validate.ClipList for kind in used))

    def test_id_must_equal_folder_name(self):
        self.add_mod(example(mod_id="another-name"))
        self.check(errors=["id 'another-name' must equal the folder name 'case'"])

    def test_two_mods_for_one_executable(self):
        for label, first, second, errors, warnings in (
            ("same game", ("steam", "1"), ("steam", "1"), ["'EXAMPLECLASSIC.exe' is already claimed by mod 'mod-a'"], []),
            ("another ID in the same store", ("steam", "1"), ("steam", "2"), [], ["'EXAMPLECLASSIC.exe' is also used by mod 'mod-a'"]),
            ("other stores, so nobody knows", ("steam", "1"), ("epic", "x"), ["is already claimed by mod 'mod-a'"], []),
            ("no store", ("steam", "1"), None, ["is already claimed by mod 'mod-a'"], []),
        ):
            with self.subTest(label):
                for mod_id, exe, store in (("mod-a", "ExampleClassic.exe", first), ("mod-b", "EXAMPLECLASSIC.exe", second)):
                    data = example(mod_id=mod_id)
                    data["game"]["executables"] = [exe]
                    data["game"]["stores"] = [{"store": store[0], "appId": store[1]}] if store else []
                    self.add_mod(data, mod_id)
                self.check(errors, warnings)

    def test_the_same_game_in_one_of_two_stores(self):
        for mod_id, epic in (("mod-a", "x"), ("mod-b", "y")):
            data = example(mod_id=mod_id)
            data["game"]["stores"] = [{"store": "steam", "appId": "1"}, {"store": "epic", "appId": epic}]
            self.add_mod(data, mod_id)
        self.check(errors=["is already claimed by mod 'mod-a'"])

    def test_no_games_with_anti_cheat(self):
        for kind in ("eac", "battleye", "vac", "other"):
            with self.subTest(kind):
                data = example()
                data["game"]["antiCheat"]["type"] = kind
                self.add_mod(data)
                self.check(errors=["Games with anti-cheat are not accepted for now"])
        with self.subTest("an offline mode does not help"):
            data["game"]["antiCheat"]["offlineModeAvailable"] = True
            self.add_mod(data)
            self.check(errors=["game/antiCheat: unknown field: offlineModeAvailable"])

    def test_no_programs_that_start_anti_cheat(self):
        for exe in ("start_protected_game.exe", "Start_Protected_Game.exe", "Example_BE.exe", "EasyAntiCheat_EOS_Setup.exe"):
            with self.subTest(exe):
                data = example()
                data["game"]["executables"].append(exe)
                self.add_mod(data)
                self.check(errors=[f"'{exe}' starts a game together with its anti-cheat"])

    def test_only_data_files_in_a_mod_folder(self):
        for name in ("helper.dll", "setup.exe", "shot.wav", "notes.txt", "README.txt", "README.md.exe", "MOD.md"):
            with self.subTest(name):
                self.add_mod(example(), files={"sounds.tsv": SOUNDS, name: b"fake"})
                self.check(errors=[f"File not allowed in a mod folder: {name}"])

    def test_no_folders_in_a_mod_folder(self):
        self.add_mod(example())
        (self.root / "mods" / "case" / "more").mkdir()
        self.check(errors=["Sub-folder not allowed in a mod folder: more"])

    def test_every_folder_has_a_mod(self):
        self.add_mod(example())
        (self.root / "mods" / "forgotten").mkdir()
        (self.root / "mods" / "forgotten" / "helper.dll").write_bytes(b"fake")
        (self.root / "mods" / "loose.txt").write_bytes(b"fake")
        self.check(errors=["mods/forgotten: There is no mod.json", "mods/loose.txt: Only folders with a mod"])

    def test_examples_are_checked_too(self):
        self.add_mod(example(mod_id="other"), "_examples/case")
        self.check(errors=["mods/_examples/case/mod.json: id 'other' must equal"])

    def test_readme_files(self):
        self.add_mod(example(), files={"sounds.tsv": SOUNDS, "README.md": "notes\r\n\tmore", "README.zh-TW.md": "說明"})
        self.check()
        for label, content, message in (("a program with another name", b"MZ\x00\x01", "Not a text file"),
                                        ("not UTF-8", b"\xff\xfe", "Not valid UTF-8"),
                                        ("too large", b"x" * (200 * 1024 + 1), "Larger than 200 KB")):
            with self.subTest(label):
                self.add_mod(example(), files={"sounds.tsv": SOUNDS, "README.md": content})
                self.check(errors=[f"README.md: {message}"])

    # ---- mod.json ---------------------------------------------------------

    def test_mod_json_is_a_small_text_file(self):
        good = json.dumps(example())
        for label, content, message in (("too large", good + " " * 64 * 1024, "Larger than 64 KB"),
                                        ("not UTF-8", good.encode() + b"\xff", "Not valid UTF-8"),
                                        ("byte order mark", "\ufeff" + good, "Invalid JSON"),
                                        ("not JSON", good[:-1], "Invalid JSON"),
                                        ("not an object", "[]", "is not of type 'object'")):
            with self.subTest(label):
                self.add_mod(content)
                self.check(errors=[message])

    def changed(self, path, value):
        """The example with one value set, or removed if value is None. path: names with / in between."""
        data = example()
        *way, last = path.split("/")
        part = data
        for name in way:
            part = part.setdefault(name, {}) if isinstance(part, dict) else part[int(name)]
        if value is None:
            del part[last]
        elif isinstance(part, list):
            part[int(last)] = value
        else:
            part[last] = value
        return data

    def test_mod_json_accepts(self):
        for path, value in (
            ("minAppVersion", "1.2.0"),
            ("description", {"en": "two\nlines"}),
            ("notes", {"en": "two\n\nlines", "zh-TW": "兩行"}),
            ("game/executables", [f"{i}.exe" for i in range(8)]),
            ("game/executables", ["GAME.EXE"]),
            ("game/executables", ["My Game v1.2 (x64).exe"]),
            ("game/executableFolder", "bin"),
            ("game/executableFolder", "Release/bin"),
            ("game/executableFolder", "a/b/c/d/e/f/g/h"),
            ("game/nativeControllers", {"switchPro": False}),
            ("game/nativeControllers", {"switchPro": True, "dualSense": False}),
            ("game/stores", [{"store": "steam", "appId": "10"}, {"store": "epic", "appId": "Example"}]),
            ("game/stores", None),
            ("game/gameVersions", None),
            ("engine/version", "2.9"),
        ):
            with self.subTest(path, value=value):
                self.add_mod(self.changed(path, value))
                self.check()

    def test_mod_json_refuses(self):
        for path, value, message in (
            ("schemaVersion", 2, "schemaVersion: 1 was expected"),
            ("schemaVersion", 1.0, "schemaVersion: must be written as 1"),
            ("minAppVersion", "1.2", "minAppVersion: '1.2' must look like 1.2.0"),
            ("minAppVersion", "1.2.0\n", "minAppVersion: line breaks"),
            ("minAppVersion", "1.٣.0", "must look like 1.2.0"),
            ("minAppVersion", "10000000000.0.0", "must look like 1.2.0"),
            ("version", "1.0", "version: '1.0' must look like 1.2.0"),
            ("id", "Bad_Name", "id: 'Bad_Name' must be small letters"),
            ("name", {"zh-TW": "範例"}, "name: 'en' is a required property"),
            ("name", {"en": "x", "English": "x"}, "name: 'English' is not a language tag"),
            ("name", {"en": "two\nlines"}, "name/en: line breaks"),
            ("notes", {"en": "a bell\x07"}, "notes/en: line breaks"),
            ("authors", [{"github": "@me"}], "authors/0/github: '@me' must be the name of a GitHub account"),
            ("game/executables", [], "game/executables"),
            ("game/executables", [f"{i}.exe" for i in range(9)], "game/executables"),
            ("game/executables", ["a.exe", "A.EXE"], "game/executables: the same name is there twice"),
            ("game/executables", ["bin/game.exe"], "'bin/game.exe' must be a plain file name"),
            ("game/executables", ["..\\game.exe"], "must be a plain file name"),
            ("game/executables", ["game.dll"], "must be a plain file name"),
            ("game/executables", ["...exe"], "must be a plain file name"),
            ("game/executables", ["game.exe\n"], "game/executables/0: line breaks"),
            ("game/executables", ["CON.exe"], "'CON.exe' is a name that Windows keeps for a device"),
            ("game/executableFolder", "../other", "game/executableFolder: '../other' must look like bin/x64"),
            ("game/executableFolder", "/bin", "must look like bin/x64"),
            ("game/executableFolder", "bin/", "must look like bin/x64"),
            ("game/executableFolder", "bin\\x64", "must look like bin/x64"),
            ("game/executableFolder", "C:/games", "must look like bin/x64"),
            ("game/executableFolder", "a/b/c/d/e/f/g/h/i", "must look like bin/x64"),
            ("game/executableFolder", "bin/nul", "'nul' is a name that Windows keeps for a device"),
            ("game/nativeControllers", {}, "game/nativeControllers"),
            ("game/nativeControllers", {"switchPro": "no"}, "game/nativeControllers/switchPro"),
            ("game/nativeControllers", {"xbox": True}, "game/nativeControllers: unknown field: xbox"),
            ("game/stores", [{"store": "steam", "appId": "abc"}], "'abc' must be the number"),
            ("game/stores", [{"store": "steam", "appId": "1"}, {"store": "steam", "appId": "2"}], "game/stores: 'steam' is there twice"),
            ("game/gameVersions", [{"version": "1", "exeSha256": "0" * 64}], "unknown field: exeSha256"),
            ("game/antiCheat", None, "'antiCheat' is a required property"),
            ("engine/adapter", None, "'adapter' is a required property"),
            ("engine/adapter", "mine", "'mine' is not one of"),
            ("engine/dllName", "XAudio2_7.dll", "dllName is only for xaudio2-27-soundlist"),
            ("outputs", {"masterGain": 1}, "outputs: unknown field: masterGain"),
            ("outputs", {"default": {"gripLeft": 1}}, "outputs: unknown field: default"),
        ):
            with self.subTest(path, value=value):
                self.add_mod(self.changed(path, value))
                self.check(errors=[message])

    def test_a_folder_with_the_name_of_a_device(self):
        for name in ("con", "com1"):  # Windows cannot even make the folder, so the name of the folder is wrong as well
            with self.subTest(name):
                self.add_mod(example(mod_id=name))
                self.check(errors=[f"id '{name}' must equal the folder name", f"'{name}' is a name that Windows keeps for a device"])

    def test_misspelled_and_old_fields(self):
        """The host app would skip them without a word."""
        for path, value in (
            ("minappversion", "1.0.0"), ("level", 1), ("mapping", []), ("sounds", {"file": "sounds.tsv"}), ("routing", {"file": "routing.tsv"}),
            ("clips", {"file": "clips.tsv"}), ("game/readsSwitchPro", True), ("game/folder", "bin"), ("game/nativeController", {"switchPro": True}),
            ("engine/type", "other"), ("engine/loader", "proxy-dll"), ("engine/file", "version.dll"),
        ):
            with self.subTest(path):
                self.add_mod(self.changed(path, value))
                self.check(errors=[f"unknown field: {path.split('/')[-1]}"])

    def test_dll_name(self):
        data = example()
        for adapter, name, errors in (
            ("xaudio2-27-soundlist", "XAudio2_7.dll", []),
            ("xaudio2-27-soundlist", "X3DAudio1_7.dll", []),
            ("xaudio2-27-soundlist", "version.dll", []),
            ("xaudio2-27-soundlist", "dinput8.dll", ["'dinput8.dll' is not one of"]),
        ):
            with self.subTest(adapter, name=name):
                data["engine"] = {"adapter": adapter, "dllName": name}
                self.add_mod(data, files={"sounds.tsv": SOUNDS.replace("xaudio2-soundlist", adapter)})
                self.check(errors)

    # ---- lists ------------------------------------------------------------

    def test_every_adapter_of_the_schema_has_its_list(self):
        schema = json.loads((REPO / "schema" / "mod.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(schema["properties"]["engine"]["properties"]["adapter"]["enum"]), sorted(validate.ADAPTERS))
        for adapter, (file, _, _) in validate.ADAPTERS.items():
            with self.subTest(adapter):  # the schema and the documentation promise this
                self.assertEqual(file, {"soundlist": "sounds.tsv", "cuelist": "sounds.tsv", "routing": "routing.tsv", "clips": "clips.tsv"}[adapter.rsplit("-", 1)[1]])

    def test_lists_accepts(self):
        for adapter, (good, others, _) in LISTS.items():
            for label, content in {"good": good, **others}.items():
                with self.subTest(adapter, what=label):
                    self.list_mod(adapter, content)
                    self.check()

    def test_lists_refuses(self):
        for adapter, (_, _, bad) in LISTS.items():
            for label, (content, messages) in bad.items():
                with self.subTest(adapter, what=label):
                    self.list_mod(adapter, content)
                    self.check(errors=[messages] if isinstance(messages, str) else messages, others=label == "lines of another adapter")

    def test_which_adapters_compare_only_the_hash(self):
        for adapter in validate.ADAPTERS:
            if not adapter.endswith("-soundlist"):
                continue
            with self.subTest(adapter):
                self.list_mod(adapter, SOUNDS.replace("xaudio2-soundlist", adapter))  # one hash with two sizes
                self.check(errors=[] if adapter.startswith("xaudio2-") else ["line 4: this adapter compares only the hash, and it is the same as in line 3"])
                self.list_mod(adapter, SOUNDS.replace("xaudio2-soundlist", adapter).replace("200\t00000000000000aa", "200\t00000000000000ab"))
                self.check()

    def test_only_the_first_problems_are_reported(self):
        self.list_mod("xaudio2-soundlist", SOUNDS_HEAD + "broken\n" * 25)
        self.check(errors=[f"line {n}: " for n in range(3, 23)] + ["5 more lines with errors"])

    def test_a_mod_brings_the_list_of_its_adapter_and_no_other(self):
        self.add_mod(example(), files={})
        self.check(errors=["sounds.tsv is missing; that is the list for xaudio2-soundlist"])
        self.add_mod(example(), files={"routing.tsv": CRI})
        self.check(errors=["routing.tsv does not belong here: xaudio2-soundlist reads sounds.tsv", "sounds.tsv is missing"])
        self.add_mod(example(), files={"sounds.tsv": SOUNDS, "clips.tsv": CLIPS})
        self.check(errors=["clips.tsv does not belong here: xaudio2-soundlist reads sounds.tsv"])

    # ---- outputs ----------------------------------------------------------

    EXPERIMENTAL = "outputs/analysis is experimental"

    def outputs(self, **outputs):
        data = example()
        data["outputs"] = outputs
        self.add_mod(data)

    def test_analysis_is_experimental(self):
        limits = {
            "envelope": {"attackMs": 1, "releaseMs": 500},
            "gate": {"thresholdDb": 0},
            "compressor": {"thresholdDb": -60, "ratio": 20},
            "curve": {"gamma": 0.3},
            "frequency": {"analysisBandHz": [20, 20000], "crossoverHz": 400},
            "emphasis": {"enabled": False, "sensitivity": 1, "strength": 2, "minIntervalMs": 10},
        }
        for label, analysis in (("empty", {}), ("values at their limits", limits)):
            with self.subTest(label):
                self.outputs(analysis=analysis)
                self.check(warnings=[self.EXPERIMENTAL])

    def test_analysis_refuses(self):
        for label, analysis, message, warnings in (
            ("unknown field", {"reverb": 1}, "unknown field: reverb", []),
            ("depends on the controller", {"frequency": {"tactileRangeHz": [40, 320]}}, "unknown field: tactileRangeHz", []),
            ("too high", {"envelope": {"attackMs": 51}}, "envelope/attackMs", []),
            ("above 0 dB", {"gate": {"thresholdDb": 1}}, "gate/thresholdDb", []),
            ("ratio below 1", {"compressor": {"ratio": 0.5}}, "compressor/ratio", []),
            ("text for true/false", {"emphasis": {"enabled": "yes"}}, "emphasis/enabled", []),
            ("range with one value", {"frequency": {"analysisBandHz": [20]}}, "analysisBandHz", []),
            ("range with three values", {"frequency": {"analysisBandHz": [20, 100, 320]}}, "analysisBandHz", []),
            ("band reversed", {"frequency": {"analysisBandHz": [8000, 20]}}, "min (8000) must be lower than max (20)", [self.EXPERIMENTAL]),
            ("min equals max", {"frequency": {"analysisBandHz": [100, 100]}}, "min (100) must be lower than max (100)", [self.EXPERIMENTAL]),
        ):
            with self.subTest(label):
                self.outputs(analysis=analysis)
                self.check(errors=[message], warnings=warnings)

    def test_crossover_outside_the_band_is_a_warning(self):
        for label, frequency, message in (
            ("set here", {"analysisBandHz": [200, 8000], "crossoverHz": 150}, "crossoverHz 150 is outside analysisBandHz [200, 8000], so the low band"),
            ("default", {"analysisBandHz": [200, 8000]}, "crossoverHz 120 (the default)"),
            ("low frequencies only", {"analysisBandHz": [20, 300], "crossoverHz": 350}, "so the high band carries no signal"),
        ):
            with self.subTest(label):
                self.outputs(analysis={"frequency": frequency})
                self.check(warnings=[self.EXPERIMENTAL, message])

    def test_blend_accepts(self):
        for label, blend in (
            ("empty", {}),
            ("only a mode", {"mode": "max"}),
            ("lowest values", {"mode": "mix", "nativeGain": 1, "audioGain": 0.01, "duckDb": 0}),
            ("highest values", {"mode": "mix", "nativeGain": 4, "audioGain": 4, "duckDb": 24}),
        ):
            with self.subTest(label):
                self.outputs(blend=blend)
                self.check()

    def test_blend_without_sound_is_a_warning(self):
        self.outputs(blend={"audioGain": 0})
        self.check(warnings=["with audioGain 0, the mod's sound effects give no haptics"])

    def test_blend_refuses(self):
        for label, blend, message in (
            ("only the game's rumble", {"mode": "nativeOnly"}, "outputs/blend/mode: 'nativeOnly' is not one of"),
            ("without the game's rumble", {"mode": "audioOnly"}, "outputs/blend/mode: 'audioOnly' is not one of"),
            ("game's rumble off", {"nativeGain": 0}, "outputs/blend/nativeGain"),
            ("game's rumble weaker", {"nativeGain": 0.99}, "outputs/blend/nativeGain"),
            ("game's rumble too strong", {"nativeGain": 4.1}, "outputs/blend/nativeGain"),
            ("mode in capitals", {"mode": "Mix"}, "outputs/blend/mode"),
            ("negative gain", {"audioGain": -0.1}, "outputs/blend/audioGain"),
            ("gain too high", {"audioGain": 4.1}, "outputs/blend/audioGain"),
            ("negative ducking", {"duckDb": -6}, "outputs/blend/duckDb"),
            ("too much ducking", {"duckDb": 25}, "outputs/blend/duckDb"),
            ("text for a number", {"duckDb": "6"}, "outputs/blend/duckDb"),
            ("unknown field", {"gain": 1}, "outputs/blend: unknown field: gain"),
            ("not an object", "mix", "outputs/blend"),
        ):
            with self.subTest(label):
                self.outputs(blend=blend)
                self.check(errors=[message])


if __name__ == "__main__":
    unittest.main()
