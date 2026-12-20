#!/usr/bin/env python3
"""Validate every mod in mods/ against the schema and the repository rules.

Usage: python scripts/validate.py [repo_root]
Exit code 0 = all good, 1 = at least one error.
Prints GitHub Actions annotations when running in CI.
"""
import json
import os
import sys
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ImportError:
    sys.exit("Missing dependency: pip install jsonschema")

ALLOWED_FILES = {"mod.json", "README.md"}
ALLOWED_PREFIX = "README."  # README.zh-TW.md, README.zh-CN.md …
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
        for f in folder.iterdir():
            if f.is_dir():
                report("error", rel, f"Sub-folder not allowed in a mod folder: {f.name}")
            elif f.name not in ALLOWED_FILES and not (f.name.startswith(ALLOWED_PREFIX) and f.suffix == ".md"):
                report("error", rel, f"File not allowed in a mod folder: {f.name}")

        try:
            data = json.loads(mod_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            report("error", rel, f"Invalid JSON: {e}")
            continue

        schema_errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
        for e in schema_errors:
            where = "/".join(str(p) for p in e.path) or "(root)"
            report("error", rel, f"{where}: {e.message}")
        if schema_errors:
            continue

        if data["id"] != folder.name:
            report("error", rel, f"id '{data['id']}' must equal the folder name '{folder.name}'")

        check_frequency(rel, data, schema)

        ac = data["game"]["antiCheat"]
        if ac["type"] != "none" and not ac.get("offlineModeAvailable", False):
            report("error", rel, "Games with active anti-cheat are only accepted when they can be played "
                                 "with it disabled (offlineModeAvailable: true). See docs/anticheat-policy.md")

        if data["level"] == 1 and "mapping" in data:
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
