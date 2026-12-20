#!/usr/bin/env python3
"""Validate every mod in mods/ against the schema and the repository rules.

Usage: python scripts/validate.py [repo_root]
Exit code 0 = all good, 1 = at least one error.
Prints GitHub Actions annotations when running in CI.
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

ALLOWED_FILES = {"mod.json", "README.md"}
ALLOWED_PREFIX = "README."  # README.zh-TW.md, README.zh-CN.md …

# Sound-list mods. The host app applies the same rules when it loads a list.
SOUND_LIST = "sounds.tsv"
SOUND_LIST_HEADER = "bytes\thash\tcategory\tname"
SOUND_LIST_MAX_BYTES = 5 * 1024 * 1024
SOUND_NAME_MAX = 128
NO_FINGERPRINT = "cbf29ce484222325"  # a sound that starts with a long silence
MAX_LINE_ERRORS = 20

IN_CI = os.environ.get("GITHUB_ACTIONS") == "true"

errors = 0
warnings = 0


def report(kind, path, msg):
    global errors, warnings
    if kind == "error":
        errors += 1
    else:
        warnings += 1
    if IN_CI:
        print(f"::{kind} file={path}::{msg}")
    else:
        print(f"[{kind.upper()}] {path}: {msg}")


def check_frequency(rel, data, schema):
    """Rules JSON Schema can't express: min < max (error), crossover outside the analysed band (warning).

    Each place is checked with the values the host would really use there:
    schema defaults, then outputs.analysis, then the mapping entry's own values.
    """
    fields = schema["$defs"]["analysis"]["properties"]["frequency"]["properties"]
    defaults = {k: v["default"] for k, v in fields.items()}
    shared = data.get("outputs", {}).get("analysis", {}).get("frequency", {})
    places = [("outputs", shared, defaults)]
    for i, entry in enumerate(data.get("mapping", [])):
        places.append((f"mapping/{i}", entry.get("analysis", {}).get("frequency", {}), {**defaults, **shared}))

    for where, own, inherited in places:
        if not own:
            continue  # nothing set here, so any problem is reported where it was set
        freq = {**inherited, **own}
        prefix = f"{where}/analysis/frequency"
        ordered = True
        for key in ("analysisBandHz", "tactileRangeHz"):
            low, high = freq[key]
            if low >= high:
                ordered = ordered and key != "analysisBandHz"
                if key in own:
                    report("error", rel, f"{prefix}/{key}: min ({low}) must be lower than max ({high})")
        low, high = freq["analysisBandHz"]
        if ordered and ("crossoverHz" in own or "analysisBandHz" in own) and not low < freq["crossoverHz"] < high:
            source = "" if "crossoverHz" in own else " (not set here, so inherited)"
            silent = "low" if freq["crossoverHz"] <= low else "high"
            report("warning", rel, f"{prefix}: crossoverHz {freq['crossoverHz']}{source} is outside analysisBandHz "
                                   f"[{low}, {high}], so the {silent} band carries no signal")


def check_blend(rel, data):
    """Warn about settings that switch off one of the two layers. They are meant for comparing, not for a published mod."""
    blend = data.get("outputs", {}).get("blend", {})
    for setting, off in (("mode 'audioOnly'", blend.get("mode") == "audioOnly"), ("nativeGain 0", blend.get("nativeGain") == 0)):
        if off:
            report("warning", rel, f"outputs/blend: with {setting}, the game's own rumble is lost")
    if blend.get("mode") == "nativeOnly":
        report("warning", rel, "outputs/blend: with mode 'nativeOnly', the mod's sound effects give no haptics")


def sound_problem(line, fields, categories, seen):
    """What is wrong with this line of sounds.tsv, or None. Adds a good one to seen."""
    if len(fields) != 4:
        return f"expected 4 tab-separated columns, found {len(fields)}"
    size, sound_hash, category, name = fields
    number = re.fullmatch(r"0*([1-9][0-9]{0,9})", size)
    if not number or int(number[1]) > 0xFFFFFFFF:
        return "bytes must be a whole number from 1 to 4294967295"
    if not re.fullmatch(r"[0-9a-f]{16}", sound_hash):
        return "hash must be 16 lowercase hexadecimal characters"
    if sound_hash == NO_FINGERPRINT:
        return f"hash {NO_FINGERPRINT} means the sound has no fingerprint, so it cannot be recognised"
    if category not in categories:
        return f"unknown category {category[:40]!r}; use one of: {', '.join(categories)}"
    # Length in UTF-16 units, which is how the host app counts.
    if not 1 <= len(name.encode("utf-16-le")) // 2 <= SOUND_NAME_MAX:
        return f"name must have 1 to {SOUND_NAME_MAX} characters"
    if any(unicodedata.category(c) == "Cc" for c in name):
        return "name must not contain control characters"
    # Different sounds can share a hash; only the pair identifies one.
    key = (int(number[1]), sound_hash)
    if key in seen:
        return f"same bytes and hash as line {seen[key]}"
    seen[key] = line
    return None


def check_sound_list(rel, path, send, is_default, categories):
    """Check sounds.tsv. rel is the path to show in messages. is_default: the mod does not set send itself."""
    if not path.is_file():
        report("error", rel, f"A sound-list mod needs a {SOUND_LIST}")
        return
    if path.stat().st_size > SOUND_LIST_MAX_BYTES:
        report("error", rel, f"Larger than {SOUND_LIST_MAX_BYTES // (1024 * 1024)} MB")
        return
    try:
        lines = [line.rstrip("\r") for line in path.read_bytes().decode("utf-8").split("\n")]
    except UnicodeDecodeError as e:
        report("error", rel, f"Not valid UTF-8 (byte {e.start})")
        return
    if lines[0] != SOUND_LIST_HEADER:
        hint = " Save the file as UTF-8 without BOM." if lines[0].startswith("\ufeff") else ""
        report("error", rel, f"The first line must be exactly: {SOUND_LIST_HEADER.replace(chr(9), '<Tab>')}.{hint}")
        return
    if lines[-1] == "":
        lines.pop()
    if len(lines) < 2:
        report("error", rel, "The list is empty")
        return

    seen, used, problems = {}, set(), []
    for line, text in enumerate(lines[1:], start=2):
        fields = text.split("\t")
        problem = sound_problem(line, fields, categories, seen)
        if problem:
            problems.append(f"line {line}: {problem}")
        else:
            used.add(fields[2])
    for problem in problems[:MAX_LINE_ERRORS]:
        report("error", rel, problem)
    if len(problems) > MAX_LINE_ERRORS:
        report("error", rel, f"{len(problems) - MAX_LINE_ERRORS} more lines with errors")
    if problems:
        return
    unused = [category for category in send if category not in used]
    if not is_default:
        for category in unused:
            report("warning", rel, f"sounds.send lists '{category}', but no sound has that category")
    elif unused == send:  # one of them missing is fine, as the author did not ask for it
        report("warning", rel, f"No sound is sent: without sounds.send, only {' and '.join(send)} are")


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
    schema = json.loads((root / "schema" / "mod.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    mods_dir = root / "mods"

    exe_owner = {}
    mod_files = sorted(mods_dir.rglob("mod.json"))
    if not mod_files:
        print("No mods found.")

    for mod_path in mod_files:
        rel = mod_path.relative_to(root).as_posix()
        folder = mod_path.parent

        # Only data files may live in a mod folder.
        for f in sorted(folder.iterdir()):
            if f.is_dir():
                report("error", rel, f"Sub-folder not allowed in a mod folder: {f.name}")
            elif f.name == SOUND_LIST:
                pass  # depends on the kind of mod; checked below
            elif f.name not in ALLOWED_FILES and not (f.name.startswith(ALLOWED_PREFIX) and f.suffix == ".md"):
                report("error", rel, f"File not allowed in a mod folder: {f.name}")

        try:
            data = json.loads(mod_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            report("error", rel, f"Invalid JSON: {e}")
            continue

        if (folder / SOUND_LIST).exists() and not (isinstance(data, dict) and "sounds" in data):
            report("error", rel, f"{SOUND_LIST} is only allowed in a sound-list mod (see engine.adapter)")

        schema_errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
        for e in schema_errors:
            where = "/".join(str(p) for p in e.path) or "(root)"
            message = e.message
            if e.validator is None:  # "routing": false or "sounds": false; jsonschema does not say where it was
                where = next((key for key, value in data.items() if value is e.instance), where)
                message = "not allowed in this kind of mod, which engine.adapter decides"
            report("error", rel, f"{where}: {message}")
        if schema_errors:
            continue

        if data["id"] != folder.name:
            report("error", rel, f"id '{data['id']}' must equal the folder name '{folder.name}'")

        check_frequency(rel, data, schema)
        check_blend(rel, data)

        ac = data["game"]["antiCheat"]
        if ac["type"] != "none" and not ac.get("offlineModeAvailable", False):
            report("error", rel, "Games with active anti-cheat are only accepted when they can be played "
                                 "with it disabled (offlineModeAvailable: true). See docs/anticheat-policy.md")

        if "sounds" in data:
            send = data["sounds"].get("send", schema["properties"]["sounds"]["properties"]["send"]["default"])
            for category in send:
                if category in ("music", "voice"):
                    report("warning", rel, f"sounds.send includes '{category}', which HapticBus is meant to keep out")
            check_sound_list((mod_path.parent / SOUND_LIST).relative_to(root).as_posix(), folder / SOUND_LIST, send,
                             "send" not in data["sounds"], schema["$defs"]["soundCategory"]["enum"])
            if "mapping" in data:
                report("warning", rel, "mapping has no effect in a sound-list mod yet")
        elif data["level"] == 1 and "mapping" in data:
            report("warning", rel, "Lv1 mod has a mapping section; consider level 2")

        if not folder.name.startswith("_") and not folder.parent.name.startswith("_"):
            for exe in data["game"]["executables"]:
                key = exe.lower()
                if key in exe_owner and exe_owner[key] != data["id"]:
                    report("error", rel, f"Executable '{exe}' is already claimed by mod '{exe_owner[key]}'")
                exe_owner.setdefault(key, data["id"])

    print(f"{len(mod_files)} mod(s) checked, {errors} error(s), {warnings} warning(s).")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
