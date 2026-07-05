# -*- coding: utf-8 -*-
"""Тестови репродуктибилности: manifest ↔ артефакти ↔ runtime индекс."""
import gzip
import hashlib
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

MANIFEST = json.loads((ROOT / "data" / "lexicon" / "manifest.json").read_text(encoding="utf-8"))
DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class TestManifestMatchesArtifacts(unittest.TestCase):
    def test_artifact_hashes(self):
        for name, info in MANIFEST["artifacts"].items():
            path = ROOT / info["path"]
            self.assertTrue(path.exists(), name)
            self.assertEqual(sha256_file(path), info["sha256_gzip"], name)
            raw = gzip.open(path, "rb").read()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),
                             info["sha256_uncompressed"], name)
            lines = [l for l in raw.decode("utf-8").split("\n") if l]
            self.assertEqual(len(lines), info["entries"], name)

    def test_source_hashes(self):
        raw_dir = ROOT / "data" / "lexicon" / "raw"
        for src in MANIFEST["sources"]:
            for fname, expected in src["files"].items():
                self.assertEqual(sha256_file(raw_dir / fname), expected, fname)

    def test_sorted_unique(self):
        info = MANIFEST["artifacts"]["competition"]
        raw = gzip.open(ROOT / info["path"], "rt", encoding="utf-8").read()
        words = [w for w in raw.split("\n") if w]
        self.assertEqual(words, sorted(words))
        self.assertEqual(len(words), len(set(words)))


class TestRuntimeIndexMatchesSnapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)

    def test_counts_match(self):
        meta = dict(self.con.execute("SELECT key, value FROM meta").fetchall())
        self.assertEqual(int(meta["competition_entries"]),
                         MANIFEST["artifacts"]["competition"]["entries"])
        self.assertEqual(meta["competition_sha256_uncompressed"],
                         MANIFEST["artifacts"]["competition"]["sha256_uncompressed"])
        n_ok = self.con.execute(
            "SELECT COUNT(*) FROM words WHERE status='ok'").fetchone()[0]
        self.assertEqual(n_ok, MANIFEST["artifacts"]["competition"]["entries"])

    def test_snapshot_sample_in_index(self):
        doc = json.loads((ROOT / "data" / "lexicon" /
                          "accepted-competition-v1.json").read_text(encoding="utf-8"))
        for w in doc["sample_words"]:
            row = self.con.execute(
                "SELECT status FROM words WHERE word=?", (w,)).fetchone()
            self.assertIsNotNone(row, w)
            self.assertEqual(row[0], "ok", w)


class TestDeterministicSerialization(unittest.TestCase):
    def test_write_gz_sorted_is_deterministic(self):
        from build_lexicon import write_gz_sorted
        import tempfile
        words = {"ЉУБАВ", "КОЊ", "ЏЕП", "АЛАТ"}
        with tempfile.TemporaryDirectory() as td:
            p1, p2 = Path(td) / "a.gz", Path(td) / "b.gz"
            i1 = write_gz_sorted(set(words), p1)
            i2 = write_gz_sorted(set(words), p2)
            self.assertEqual(p1.read_bytes(), p2.read_bytes())
            self.assertEqual(i1["sha256_gzip"], i2["sha256_gzip"])


if __name__ == "__main__":
    unittest.main()
