#!/usr/bin/env python3
"""Build the site the host app downloads mods from.

Usage: python scripts/build_index.py [repo_root] [out_dir]
Writes:
  <out>/index.json                 list of all published mods
  <out>/mods/<id>/mod.json         each mod, unchanged
  <out>/schema/mod.schema.json     the schema
Folders whose name starts with "_" (examples) are not published.
Run scripts/validate.py first.
"""
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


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
        raw = mod_path.read_bytes()
        data = json.loads(raw)
        dest = out / "mods" / data["id"]
        dest.mkdir()
        (dest / "mod.json").write_bytes(raw)
        entries.append({
            "id": data["id"],
            "name": data["name"],
            "version": data["version"],
            "level": data["level"],
            "engine": data["engine"]["type"],
            "executables": data["game"]["executables"],
            "stores": data["game"].get("stores", []),
            "antiCheat": data["game"]["antiCheat"],
            "path": f"mods/{data['id']}/mod.json",
            "sha256": hashlib.sha256(raw).hexdigest(),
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
