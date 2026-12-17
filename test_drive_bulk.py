import tempfile
from pathlib import Path
import unittest
import drive_bulk as b
from test_converter import create_fixture


class DriveTest(unittest.TestCase):
    def test_paths(self):
        for names in (["../bad.pdf"], ["a.pdf", "A.pdf"], ["/x.pdf"], []):
            with self.assertRaises(ValueError):
                b.checked(names)

    def test_bulk(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / b.INBOX / "2026"
            folder.mkdir(parents=True)
            for i in range(16):
                create_fixture(folder / f"{i} {'PARTS' if i%2 else 'INSTALL'}.pdf", i, photo=False)
            before = {p:b.c.sha256_file(p) for p in folder.iterdir()}
            store = b.Store(d)
            pilot = b.run(store)
            self.assertEqual(len(pilot["files"]), 15)
            with self.assertRaises(ValueError):
                b.run(store, "bulk", pilot["id"])
            data = b.run(store, "bulk", pilot["id"], True)
            self.assertEqual(len(data["files"]), 16)
            self.assertEqual({r["result"] for r in data["files"]}, {"PASS"})
            self.assertEqual(before, {p:b.c.sha256_file(p) for p in folder.iterdir()})
            self.assertEqual(len(list((Path(d)/b.READY).rglob("*.pdf"))), 16)
            create_fixture(folder / "1 PARTS.pdf", 1234, photo=False)
            again = b.run(store, "bulk", pilot["id"], True, data["id"] + "/summary")
            self.assertEqual(sum(r.get("reused", False) for r in again["files"]), 15)
