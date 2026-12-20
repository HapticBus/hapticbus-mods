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

from test_validate import REPO, SOUNDS, example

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
        cls.add_mod(example("example-lv1", "plain-mod"), {"README.md": b"notes"})
        cls.add_mod(example("example-soundlist", "list-mod"), {"README.md": b"notes", "sounds.tsv": SOUND_LIST})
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

    def test_sound_list_mod_has_two_files(self):
        self.assertEqual(self.paths("list-mod"), ["mods/list-mod/mod.json", "mods/list-mod/sounds.tsv"])

    def test_other_mods_have_one_file(self):
        self.assertEqual(self.paths("plain-mod"), ["mods/plain-mod/mod.json"])

    def test_examples_are_not_published(self):
        self.assertEqual(sorted(self.mods), ["list-mod", "plain-mod"])
        self.assertEqual(sorted(p.name for p in (self.out / "mods").iterdir()), ["list-mod", "plain-mod"])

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
