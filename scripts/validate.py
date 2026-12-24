#!/usr/bin/env python3
"""Validate every mod in mods/ against the schema and the repository rules.

Usage: python scripts/validate.py [repo_root]
Exit code 0 = all good, 1 = at least one error.
Prints GitHub Actions annotations when running in CI.

It accepts no mod that the host app would refuse, and it is stricter: the host app skips fields
and columns that it does not know, so only this script finds a misspelled one.
"""
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ImportError:
    sys.exit("Missing dependency: pip install jsonschema")

README = re.compile(r"README(\.[A-Za-z0-9-]+)?\.md")  # README.md, README.zh-TW.md …
MOD_MAX_BYTES = 64 * 1024
README_MAX_BYTES = 200 * 1024
MAX_LINE_ERRORS = 20

# Whatever a list names vibrates. Music and speech are left out of it, so there is no category for them.
CATEGORIES = ("sfx", "vocal", "footstep", "ui", "ambience", "other")
NO_FINGERPRINT = "cbf29ce484222325"  # a sound that starts with a long silence

# In place of the regular expression, which would tell most people nothing.
PLAIN = {
    "id": "must be small letters and digits, in words joined by hyphens, like my-game",
    "version": "must look like 1.2.0",
    "minAppVersion": "must look like 1.2.0",
    "github": "must be the name of a GitHub account, without @",
    "executables": "must be a plain file name that ends in .exe, without folders",
    "executableFolder": "must look like bin/x64: at most 8 folders separated by /, without one at the start or the end",
    "appId": "must be the number from the address of the game's Steam page",
    "name": "is not a language tag; those look like en or zh-TW",
    "description": "is not a language tag; those look like en or zh-TW",
    "notes": "is not a language tag; those look like en or zh-TW",
}

IN_CI = os.environ.get("GITHUB_ACTIONS") == "true"

errors = 0
warnings = 0


def report(kind, path, msg):
    global errors, warnings
    if kind == "error":
        errors += 1
    else:
        warnings += 1
    msg = "".join("?" if unicodedata.category(c) == "Cc" else c for c in msg)  # it may quote the mod
    if IN_CI:
        print(f"::{kind} file={path}::{msg}")
    else:
        print(f"[{kind.upper()}] {path}: {msg}")


def read_text(rel, path, max_bytes):
    """The text of a file, or None after reporting why it is not acceptable."""
    if path.stat().st_size > max_bytes:
        size = f"{max_bytes // (1024 * 1024)} MB" if max_bytes >= 1024 * 1024 else f"{max_bytes // 1024} KB"
        report("error", rel, f"Larger than {size}")
        return None
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as e:
        report("error", rel, f"Not valid UTF-8 (byte {e.start})")
        return None


def has_control(text, allowed=""):
    return any(unicodedata.category(c) == "Cc" and c not in allowed for c in text)


def same_case(text):
    """For comparing names the way Windows does, without regard to capital and small letters."""
    return "".join(upper if len(upper := c.upper()) == 1 else c for c in text)


# ---- the lists ------------------------------------------------------------
#
# One class for each kind of line. line() gets the fields of one line and raises LineError if they are
# not acceptable; end() returns what is wrong with the list as a whole. The host app applies the same rules.

class LineError(Exception):
    """What is wrong with one line of a list."""


def need(ok, message):
    if not ok:
        raise LineError(message)


def need_category(word, *also):
    if word in ("music", "voice"):
        raise LineError(f"'{word}' must not be listed: whatever is in the list vibrates, and music and speech must not")
    need(word in CATEGORIES or word in also, f"unknown category {word[:40]!r}; use one of: {', '.join(CATEGORIES + also)}")


def need_number(field, most, message, least=0, digits=None):
    """A whole number, written with nothing but digits."""
    need(re.fullmatch("[0-9]+", field) and (digits is None or len(field) <= digits), message)
    number = field.lstrip("0") or "0"
    need(len(number) <= 10 and least <= int(number) <= most, message)
    return int(number)


def need_name(field):
    """A name that may contain * for any characters."""
    need(field.count("*") <= 4, "a name may contain * at most four times")


def need_new(key, line, seen, message):
    need(key not in seen, f"{message} line {seen.get(key)}")
    seen[key] = line


class SoundList:
    """Sounds that are recognised by their data."""
    columns = ("bytes", "hash", "category", "name")
    max_field = 512
    hash_only = False  # whether the adapter compares nothing but the hash

    def __init__(self, programs):
        self.seen = {}

    def line(self, number, fields):
        size, sound_hash, category, name = fields
        size = need_number(size, 0xFFFFFFFF, "bytes must be a whole number from 1 to 4294967295", least=1)
        need(re.fullmatch("[0-9a-f]{16}", sound_hash), "hash must be 16 lowercase hexadecimal characters")
        need(sound_hash != NO_FINGERPRINT, f"hash {NO_FINGERPRINT} means the sound has no fingerprint, so it cannot be recognised")
        need_category(category)
        # Length in UTF-16 units, which is how the host app counts.
        need(len(name.encode("utf-16-le")) // 2 <= 128, "name must have 1 to 128 characters")
        if self.hash_only:
            need_new(sound_hash, number, self.seen, "this adapter compares only the hash, and it is the same as in")
        else:
            need_new((size, sound_hash), number, self.seen, "same bytes and hash as")

    def end(self):
        return [] if self.seen else ["The list is empty"]


class HashList(SoundList):
    hash_only = True


class CueList:
    """Cues of CRI. A game can ask for one by its number, its place or its name, so none of them may lead to two."""
    columns = ("sheet", "id", "index", "category", "name")
    max_field = 128

    def __init__(self, programs):
        self.seen = {}

    def line(self, number, fields):
        sheet, cue, index, category, name = fields
        need(len(sheet.encode("utf-8")) <= 100, "sheet must not be longer than 100 bytes")
        cue = need_number(cue, 999999999, "id must be a whole number from 0 to 999999999", digits=9)
        index = need_number(index, 65535, "index must be a whole number from 0 to 65535", digits=9)
        need_category(category)
        for what, value in (("id", cue), ("index", index), ("name", name)):
            need_new((sheet, what, value), number, self.seen, f"in this sheet, the {what} is the same as in")

    def end(self):
        return [] if self.seen else ["The list is empty"]


class Lines:
    """Lists whose lines start with a word that says what the line is."""
    columns = None
    max_field = 100
    kinds = {}  # {word: (how the line looks, fewest fields, most fields, most lines)}

    def __init__(self, programs):
        self.programs = {same_case(program) for program in programs}
        self.count = dict.fromkeys(self.kinds, 0)

    def line(self, number, fields):
        kind = fields[0]
        need(kind in self.kinds, f"unknown line {kind[:40]!r}; use one of: {', '.join(self.kinds)}")
        looks, fewest, most, lines = self.kinds[kind]
        need(fewest <= len(fields) <= most, f"a '{kind}' line must look like this, with tabs in between: {looks}")
        self.count[kind] += 1
        need(self.count[kind] <= lines, f"more than {lines} '{kind}' line{'s' if lines > 1 else ''}")
        getattr(self, kind)(number, *fields[1:])

    def missing(self, *kinds):
        return [f"There is no '{kind}' line" for kind in kinds if not self.count[kind]]


class CriRouting(Lines):
    kinds = {
        "finalise": ("finalise, function", 2, 2, 1),
        "bus": ("bus, name, category, then up to 8 further buses", 3, 11, 32),
        "sound": ("sound, group, name, loop or any, category", 5, 5, 256),
        "mute": ("mute, bus, name", 3, 3, 64),
    }

    def __init__(self, programs):
        super().__init__(programs)
        self.buses = {}

    def finalise(self, line, function):
        need(re.fullmatch("CRIWARE[0-9A-F]{8}", function), "the function must be CRIWARE and 8 capital hexadecimal characters")

    def bus(self, line, name, category, *further):
        need_category(category)
        need_new(name, line, self.buses, "same bus as")

    def sound(self, line, group, name, playing, category):
        need_name(name)
        need(playing in ("loop", "any"), "the fourth column must be loop or any")
        need_category(category)

    def mute(self, line, bus, name):
        need(bus in self.buses, "the bus must have a 'bus' line above this one")
        need_name(name)

    def end(self):
        return self.missing("finalise", "bus", "sound")


class WwiseRouting(Lines):
    kinds = {
        "library": ("library, program", 2, 2, 1),
        "engine": ("engine, version", 2, 2, 1),
        "bus": ("bus, name, category, then up to 8 further buses", 3, 11, 32),
        "slot": ("slot, bus, number", 3, 3, 32),
    }
    max_different = 40

    def __init__(self, programs):
        super().__init__(programs)
        self.sent, self.further, self.slots = {}, {}, {}

    @staticmethod
    def short_id(field):
        """What Wwise knows a bus by: the hash of its name (32-bit FNV-1 of the small letters), or the number itself."""
        if re.fullmatch("[1-9][0-9]{0,9}", field):
            need(int(field) <= 0xFFFFFFFF, "the number of a bus must be from 1 to 4294967295")
            return int(field)
        need(re.fullmatch("[A-Za-z_ ][A-Za-z0-9_ ]*", field),
             "a bus is written as its number, or as its name with nothing but letters A to Z, digits, spaces and _")
        value = 2166136261
        for char in field.lower():
            value = value * 16777619 % 2**32 ^ ord(char)
        return value

    def library(self, line, program):
        need(same_case(program) in self.programs, "the program must be one of game.executables in mod.json")

    def engine(self, line, version):
        need(version == "wwise-2016.2", "the only version so far is wwise-2016.2")

    def bus(self, line, name, category, *further):
        need_category(category)
        bus = self.short_id(name)
        need_new(bus, line, self.sent, "same bus as")
        way = [self.short_id(other) for other in further]
        need(bus not in way and len(set(way)) == len(way), "a bus is there twice in this line")
        for other in way:
            self.further.setdefault(other, line)

    def slot(self, line, name, number):
        bus = self.short_id(name)
        need(bus in self.sent, "the bus must have a 'bus' line above this one")
        need(number in ("0", "1", "2", "3"), "the slot must be 0, 1, 2 or 3")
        need_new(bus, line, self.slots, "same bus as")

    def end(self):
        problems = self.missing("library", "engine", "bus")
        for bus, line in self.sent.items():
            if bus in self.further:
                problems.append(f"line {self.further[bus]}: sounds pass through the bus of line {line}, "
                                "which is sent as well, so they would be sent twice")
        different = len(self.sent.keys() | self.further.keys())
        if different > self.max_different:
            problems.append(f"{different} different buses; at most {self.max_different} are possible")
        return problems


class ScreamRouting(Lines):
    kinds = {
        "group": ("group, number, category", 3, 3, 64),
        "stem": ("stem, name, category", 3, 3, 160),
        "rumble": ("rumble, hold", 2, 2, 1),
    }

    def __init__(self, programs):
        super().__init__(programs)
        self.groups, self.stems = {}, {}
        self.sends = False

    def group(self, line, number, category):
        need(re.fullmatch("0|[1-9][0-9]?", number) and int(number) <= 63, "the group must be a number from 0 to 63")
        need_category(category, "named")
        need_new(number, line, self.groups, "same group as")
        self.sends |= category != "named"

    def stem(self, line, name, category):
        need(re.fullmatch("[a-z0-9_-]{1,60}", name), "a stem is 1 to 60 small letters, digits, - and _")
        need_category(category, "never")
        need_new(name, line, self.stems, "same stem as")
        self.sends |= category != "never"

    def rumble(self, line, word):
        need(word == "hold", "the second column must be hold")

    def end(self):
        nothing = [] if self.sends else ["No sound is sent: every group is 'named' and every stem is 'never'"]
        return self.missing("group", "stem") or nothing


class ClipList(Lines):
    max_field = 200
    kinds = {
        "clip": ("clip, name, category", 3, 3, sys.maxsize),
        "skip": ("skip, name", 2, 2, 1000),
        "rumble": ("rumble, plug-in, function", 3, 3, 1),
    }

    def __init__(self, programs):
        super().__init__(programs)
        self.names = {}
        self.wide = {}  # clip lines with a *

    def clip(self, line, name, category):
        need_name(name)
        need_category(category)
        need_new(same_case(name), line, self.names, "same name as")
        if "*" in name:
            self.wide[same_case(name)] = line

    def skip(self, line, name):
        need_name(name)
        need_new(same_case(name), line, self.names, "same name as")
        for pattern, above in self.wide.items():
            need(not fits(pattern, same_case(name)),
                 f"this 'skip' line keeps nothing out, because line {above} already covers the name; put it above that line")

    def rumble(self, line, plugin, function):
        need((plugin, function) == ("XInputInterface64.dll", "XInputGamePadSetState"),
             "the only function so far is XInputGamePadSetState of XInputInterface64.dll")

    def end(self):
        return self.missing("clip")


def fits(pattern, name):
    """Whether the pattern covers the name. * stands for any characters, also none."""
    first, *middle, last = pattern.split("*")
    if not name.startswith(first):
        return False
    start = len(first)
    for part in middle:
        start = name.find(part, start)
        if start < 0:
            return False
        start += len(part)
    return len(name) - len(last) >= start and name.endswith(last)


# What each adapter reads: {ID: (file, most bytes, class)}. The IDs are those in the schema.
ADAPTERS = {
    "xaudio2-soundlist": ("sounds.tsv", 5 * 1024 * 1024, SoundList),
    "xaudio2-27-soundlist": ("sounds.tsv", 5 * 1024 * 1024, SoundList),
    "fmod-soundlist": ("sounds.tsv", 5 * 1024 * 1024, HashList),
    "fmodex-soundlist": ("sounds.tsv", 5 * 1024 * 1024, HashList),
    "serious-soundlist": ("sounds.tsv", 5 * 1024 * 1024, HashList),
    "cri-cuelist": ("sounds.tsv", 4 * 1024 * 1024, CueList),
    "cri-routing": ("routing.tsv", 60 * 1024, CriRouting),
    "wwise-routing": ("routing.tsv", 60 * 1024, WwiseRouting),
    "scream-nca-routing": ("routing.tsv", 60 * 1024, ScreamRouting),
    "unity-clips": ("clips.tsv", 500 * 1024, ClipList),
}
LISTS = sorted({file for file, _, _ in ADAPTERS.values()})


def first_line_problem(first, adapter):
    """What is wrong with the first line of a list, or None."""
    wanted = f"# hapticbus {adapter} 1"
    if first == wanted:
        return None
    if first.startswith("\ufeff"):
        return "Save the file as UTF-8 without BOM"
    other = re.fullmatch(r"# hapticbus (\S+) \S+", first)
    if other and other[1] != adapter:
        return f"This list is for {other[1][:40]}, but engine.adapter in mod.json is {adapter}"
    return f"The first line must be exactly: {wanted}"


def check_list(rel, path, adapter, programs):
    """Check the list of a mod. rel is the path to show in messages."""
    _, max_bytes, kind = ADAPTERS[adapter]
    text = read_text(rel, path, max_bytes)
    if text is None:
        return
    lines = [line.rstrip("\r") for line in text.split("\n")]
    problem = first_line_problem(lines[0], adapter)
    if problem:
        report("error", rel, problem)
        return

    reader, problems = kind(programs), []
    columns_due = kind.columns is not None
    for number, line in enumerate(lines[1:], start=2):
        if not line:
            continue
        if line.startswith("#"):
            if has_control(line, "\t"):
                problems.append(f"line {number}: must not contain control characters")
            continue
        fields = line.split("\t")
        if columns_due:
            if tuple(fields) != kind.columns:
                report("error", rel, f"line {number}: must be exactly the names of the columns, with tabs in between: {', '.join(kind.columns)}")
                return
            columns_due = False
            continue
        try:
            if kind.columns:
                need(len(fields) == len(kind.columns), f"expected {len(kind.columns)} tab-separated columns, found {len(fields)}")
            for column, field in enumerate(fields):
                what = kind.columns[column] if kind.columns else f"column {column + 1}"
                need(field, f"{what} is empty")
                need(len(field.encode("utf-8")) <= kind.max_field, f"{what} is longer than {kind.max_field} bytes")
                need(not has_control(field), f"{what} must not contain control characters")
            reader.line(number, fields)
        except LineError as e:
            problems.append(f"line {number}: {e}")
    for problem in problems[:MAX_LINE_ERRORS]:
        report("error", rel, problem)
    if len(problems) > MAX_LINE_ERRORS:
        report("error", rel, f"{len(problems) - MAX_LINE_ERRORS} more lines with errors")
    if not problems:  # otherwise a line that is only misspelled would be reported as missing, too
        for problem in reader.end():
            report("error", rel, problem)


# ---- mod.json -------------------------------------------------------------

def schema_message(error):
    """The message of the schema check, in plain words where the original is hard to read."""
    field = next((part for part in reversed(error.path) if isinstance(part, str)), "")
    if error.validator == "additionalProperties" and error.validator_value is False:
        unknown = sorted(set(error.instance) - set(error.schema.get("properties", {})))
        return f"unknown field{'s' if len(unknown) > 1 else ''}: {', '.join(unknown)}"
    if error.validator == "pattern" and field in PLAIN:
        return f"{error.instance[:80]!r} {PLAIN[field]}"
    if error.validator == "const" and "dependentSchemas" in error.schema_path:
        return "dllName is only for xaudio2-27-soundlist"
    return error.message


def strings(value, path=()):
    """Every text in mod.json with the way to it, names of fields included."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, inner in value.items():
            yield path, key
            yield from strings(inner, path + (key,))
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            yield from strings(inner, path + (str(i),))


def is_device(name):
    """Names that Windows keeps for devices, whatever comes after the first dot."""
    return re.match(r"(con|prn|aux|nul|com[0-9]|lpt[0-9]) *(\.|\Z)", name, re.IGNORECASE)


def check_game(rel, data):
    """Rules for the game that JSON Schema cannot express, or only in a way that nobody could read."""
    game = data["game"]
    if len({same_case(exe) for exe in game["executables"]}) != len(game["executables"]):
        report("error", rel, "game/executables: the same name is there twice; Windows does not tell capital and small letters apart")
    for name in [data["id"], *game["executables"], *game.get("executableFolder", "").split("/")]:
        if is_device(name):
            report("error", rel, f"'{name}' is a name that Windows keeps for a device")
    for exe in game["executables"]:
        low = exe.lower()
        if "anticheat" in low or low.startswith("start_protected_game") or low.endswith("_be.exe"):
            report("error", rel, f"'{exe}' starts a game together with its anti-cheat, and games with anti-cheat are not accepted for now")
    stores = [s["store"] for s in game.get("stores", [])]
    for store in sorted({s for s in stores if stores.count(s) > 1}):
        report("error", rel, f"game/stores: '{store}' is there twice")
    if game["antiCheat"]["type"] != "none":
        report("error", rel, "Games with anti-cheat are not accepted for now, not even if they can be played without it. See https://github.com/HapticBus/HapticBus/blob/main/docs/anticheat-policy.md")


def check_outputs(rel, data, schema):
    """Rules JSON Schema can't express: min < max (error), and settings that are allowed but rarely meant (warnings)."""
    outputs = data.get("outputs", {})
    if outputs.get("blend", {}).get("audioGain") == 0:
        report("warning", rel, "outputs/blend: with audioGain 0, the mod's sound effects give no haptics")
    if "analysis" not in outputs:
        return
    report("warning", rel, "outputs/analysis is experimental: its settings may still change, and the mod would then feel different. Leave it out for now")
    own = outputs["analysis"].get("frequency", {})
    fields = schema["$defs"]["analysis"]["properties"]["frequency"]["properties"]
    low, high = own.get("analysisBandHz", fields["analysisBandHz"]["default"])
    crossover = own.get("crossoverHz", fields["crossoverHz"]["default"])
    if low >= high:
        report("error", rel, f"outputs/analysis/frequency/analysisBandHz: min ({low}) must be lower than max ({high})")
    elif own and not low < crossover < high:
        source = "" if "crossoverHz" in own else " (the default)"
        silent = "low" if crossover <= low else "high"
        report("warning", rel, f"outputs/analysis/frequency: crossoverHz {crossover}{source} is outside analysisBandHz "
                               f"[{low}, {high}], so the {silent} band carries no signal")


def other_game(first, second):
    """Whether two mods are surely for different games: some store has both, under different IDs, and none under the same."""
    first, second = ({s["store"]: s["appId"] for s in data["game"].get("stores", [])} for data in (first, second))
    shared = first.keys() & second.keys()
    return bool(shared) and all(first[store] != second[store] for store in shared)


def check_mod(root, folder, schema, validator):
    """Check one mod folder. Returns what is in mod.json if it is good enough to be compared with other mods."""
    mod_path = folder / "mod.json"
    rel = mod_path.relative_to(root).as_posix()
    if not mod_path.is_file():
        report("error", folder.relative_to(root).as_posix(), "There is no mod.json in this folder")
        return None

    # Only data files may live in a mod folder.
    for f in sorted(folder.iterdir()):
        if f.is_dir():
            report("error", rel, f"Sub-folder not allowed in a mod folder: {f.name}")
        elif README.fullmatch(f.name):
            text = read_text(f.relative_to(root).as_posix(), f, README_MAX_BYTES)
            if text is not None and has_control(text, "\t\r\n"):
                report("error", f.relative_to(root).as_posix(), "Not a text file: it contains control characters")
        elif f.name != "mod.json" and f.name not in LISTS:
            report("error", rel, f"File not allowed in a mod folder: {f.name}")

    text = read_text(rel, mod_path, MOD_MAX_BYTES)
    if text is None:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        report("error", rel, f"Invalid JSON: {e}")
        return None

    schema_errors = sorted(validator.iter_errors(data), key=lambda e: [str(part) for part in e.path])
    for e in schema_errors:
        report("error", rel, f"{'/'.join(str(p) for p in e.path) or '(root)'}: {schema_message(e)}")
    # Also because $ in a pattern lets a line break at the end pass.
    broken = [path for path, value in strings(data) if has_control(value, "\n" if path[:1] in (("description",), ("notes",)) else "")]
    for path in broken:
        report("error", rel, f"{'/'.join(path) or '(root)'}: line breaks and other control characters are not allowed here")
    if schema_errors or broken:
        return None

    if not isinstance(data["schemaVersion"], int):  # 1.0 is the same number, but not for the host app
        report("error", rel, "schemaVersion: must be written as 1")
    if data["id"] != folder.name:
        report("error", rel, f"id '{data['id']}' must equal the folder name '{folder.name}'")
    check_game(rel, data)
    check_outputs(rel, data, schema)

    adapter = data["engine"]["adapter"]
    wanted = ADAPTERS[adapter][0]
    for name in LISTS:
        if name != wanted and (folder / name).exists():
            report("error", rel, f"{name} does not belong here: {adapter} reads {wanted}")
    if (folder / wanted).is_file():
        check_list((folder / wanted).relative_to(root).as_posix(), folder / wanted, adapter, data["game"]["executables"])
    else:
        report("error", rel, f"{wanted} is missing; that is the list for {adapter}")
    return data


def main(args):
    global errors, warnings
    errors = warnings = 0
    root = Path(args[0] if args else Path(__file__).resolve().parent.parent)
    schema = json.loads((root / "schema" / "mod.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)

    # A folder whose name starts with "_" holds folders of mods that are not published.
    published, unpublished = [], []
    for entry in sorted((root / "mods").glob("*")):
        if entry.is_dir() and entry.name.startswith("_"):
            unpublished += sorted(entry.iterdir())
        else:
            published.append(entry)
    for folders in published, unpublished:
        for path in [p for p in folders if not p.is_dir()]:
            report("error", path.relative_to(root).as_posix(), "Only folders with a mod are allowed here")
            folders.remove(path)
    if not published and not unpublished:
        print("No mods found.")

    for folder in unpublished:
        check_mod(root, folder, schema, validator)
    exe_owner = {}
    for folder in published:
        data = check_mod(root, folder, schema, validator)
        if data is None:
            continue
        rel = (folder / "mod.json").relative_to(root).as_posix()
        for exe in {same_case(exe): exe for exe in data["game"]["executables"]}.values():
            owners = exe_owner.setdefault(same_case(exe), [])
            for owner in owners:
                if other_game(owner, data):  # many games call their program Game.exe
                    report("warning", rel, f"Executable '{exe}' is also used by mod '{owner['id']}', for a game with another store ID. "
                                           "Both cannot be switched on at the same time")
                else:
                    report("error", rel, f"Executable '{exe}' is already claimed by mod '{owner['id']}'. If these are two different games, "
                                         "both mods must give the ID of the game in the same store")
            owners.append(data)

    print(f"{len(published) + len(unpublished)} mod(s) checked, {errors} error(s), {warnings} warning(s).")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
