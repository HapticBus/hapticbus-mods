#!/usr/bin/env python3
"""Tests for scripts/build_index.py: what is published, and that the index describes it exactly.

Usage: python -m unittest discover -s tests
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_validate import CLIPS, REPO, SOUNDS, WWISE, example

# Windows line endings on purpose: the published file must keep every byte.
SOUND_LIST = SOUNDS.replace("\n", "\r\n").encode("utf-8")


class BuildIndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(tempfile.mkdtemp(prefix="hapticbus-test-"))
        cls.addClassCleanup(shutil.rmtree, tmp)
        cls.root, cls.out = tmp / "repo", tmp / "dist"
        shutil.copytree(REPO / "schema", cls.root / "schema")
        shutil.copytree(REPO / "mods" / "_examples", cls.root / "mods" / "_examples")
        cls.add_mod(example("example-soundlist", "sound-mod"), {"README.md": b"notes", "sounds.tsv": SOUND_LIST})
        cls.add_mod(example("example-routing", "bus-mod"), {"README.zh-TW.md": b"notes", "routing.tsv": WWISE.encode()})
        cls.add_mod(example("example-clips", "clip-mod"), {"clips.tsv": CLIPS.encode()})
        subprocess.run([sys.executable, str(REPO / "scripts" / "build_index.py"), str(cls.root), str(cls.out)],
                       check=True, capture_output=True)
        cls.index = json.loads((cls.out / "index.json").read_text(encoding="utf-8"))
        cls.mods = {mod["id"]: mod for mod in cls.index["mods"]}

    @classmethod
    def add_mod(cls, data, files):
        folder = cls.root / "mods" / data["id"]
        folder.mkdir(parents=True)
        (folder / "mod.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        for name, content in files.items():
            (folder / name).write_bytes(content)

    def paths(self, mod_id):
        return [f["path"] for f in self.mods[mod_id]["files"]]

    def test_every_mod_has_mod_json_and_its_list(self):
        for mod_id, name in (("sound-mod", "sounds.tsv"), ("bus-mod", "routing.tsv"), ("clip-mod", "clips.tsv")):
            with self.subTest(mod_id):
                self.assertEqual(self.paths(mod_id), [f"mods/{mod_id}/mod.json", f"mods/{mod_id}/{name}"])

    def test_the_index_names_the_adapter(self):
        self.assertEqual({mod_id: mod["adapter"] for mod_id, mod in self.mods.items()},
                         {"sound-mod": "xaudio2-soundlist", "bus-mod": "wwise-routing", "clip-mod": "unity-clips"})

    def test_examples_are_not_published(self):
        self.assertEqual(sorted(self.mods), ["bus-mod", "clip-mod", "sound-mod"])
        self.assertEqual(sorted(p.name for p in (self.out / "mods").iterdir()), ["bus-mod", "clip-mod", "sound-mod"])

    def test_size_and_hash_match_the_published_files(self):
        for mod in self.index["mods"]:
            for f in mod["files"]:
                with self.subTest(f["path"]):
                    content = (self.out / f["path"]).read_bytes()
                    self.assertEqual(f["bytes"], len(content))
                    self.assertEqual(f["sha256"], hashlib.sha256(content).hexdigest())

    def test_files_are_published_unchanged(self):
        for mod in self.index["mods"]:
            for f in mod["files"]:
                with self.subTest(f["path"]):
                    self.assertEqual((self.out / f["path"]).read_bytes(), (self.root / f["path"]).read_bytes())

    def test_nothing_else_is_published(self):
        listed = sorted(f["path"] for mod in self.index["mods"] for f in mod["files"])
        published = sorted(p.relative_to(self.out).as_posix() for p in (self.out / "mods").rglob("*") if p.is_file())
        self.assertEqual(published, listed)

    def test_path_and_sha256_still_describe_mod_json(self):
        for mod in self.index["mods"]:
            with self.subTest(mod["id"]):
                first = mod["files"][0]
                self.assertEqual((mod["path"], mod["sha256"]), (first["path"], first["sha256"]))


if __name__ == "__main__":
    unittest.main()
