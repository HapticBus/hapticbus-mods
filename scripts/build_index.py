#!/usr/bin/env python3
"""Build the site the host app downloads mods from.

Usage: python scripts/build_index.py [repo_root] [out_dir]
Writes:
  <out>/index.json                 list of all published mods
  <out>/mods/<id>/mod.json         each mod, unchanged
  <out>/mods/<id>/<list>           its list, unchanged: sounds.tsv, routing.tsv or clips.tsv
  <out>/schema/mod.schema.json     the schema
Each mod in index.json has "files": every file the host app has to download, with its path
relative to the site root, its size in bytes and its SHA-256. "path" and "sha256" of the mod
itself are those of mod.json.
Folders whose name starts with "_" (examples) are not published.
Run scripts/validate.py first.
"""
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

# Every mod has mod.json and one of the lists. A README is for people browsing the repository.
PUBLISHED_FILES = ("mod.json", "sounds.tsv", "routing.tsv", "clips.tsv")


def publish_files(folder, mod_id, out):
    """Copy the mod's files byte for byte and return their entries for the index."""
    files = []
    for name in PUBLISHED_FILES:
        source = folder / name
        if not source.is_file():
            continue
        content = source.read_bytes()
        path = f"mods/{mod_id}/{name}"
        (out / path).write_bytes(content)
        files.append({"path": path, "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)})
    return files


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
    out = Path(sys.argv[2] if len(sys.argv) > 2 else root / "dist")
    if out.exists():
        shutil.rmtree(out)
    (out / "mods").mkdir(parents=True)
    (out / "schema").mkdir()
    shutil.copy2(root / "schema" / "mod.schema.json", out / "schema" / "mod.schema.json")

    entries = []
    for mod_path in sorted((root / "mods").glob("*/mod.json")):
        if mod_path.parent.name.startswith("_"):
            continue
        data = json.loads(mod_path.read_bytes())
        (out / "mods" / data["id"]).mkdir()
        files = publish_files(mod_path.parent, data["id"], out)
        entries.append({
            "id": data["id"],
            "name": data["name"],
            "version": data["version"],
            "adapter": data["engine"]["adapter"],
            "executables": data["game"]["executables"],
            "stores": data["game"].get("stores", []),
            "antiCheat": data["game"]["antiCheat"],
            "path": files[0]["path"],
            "sha256": files[0]["sha256"],
            "files": files,
        })

    index = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mods": entries,
    }
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Published {len(entries)} mod(s) to {out}")


if __name__ == "__main__":
    main()
