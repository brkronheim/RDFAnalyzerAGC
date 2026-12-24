"""Stdlib coverage guards; no Runner, array imports, data or child execution."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import coffea_coverage


class CoverageTest(unittest.TestCase):
    def test_exact_ranges_and_replay_aliases(self):
        files = [dict(url="/pass0/input.root", entries=3), dict(url="/pass1/input.root", entries=3)]
        chunks = [dict(filename=files[index]["url"], start=0, stop=3, entries=3) for index in (0, 1)]
        self.assertEqual(coffea_coverage.exact_coverage(files, chunks), dict(complete=True, files=2, chunks=2, entries=6))
        for invalid in (chunks[:1], chunks + chunks[:1],
                        [dict(filename="/unknown.root", start=0, stop=3, entries=3)],
                        [dict(filename=files[0]["url"], start=1, stop=3, entries=2)]):
            with self.subTest(chunks=invalid), self.assertRaises(ValueError):
                coffea_coverage.exact_coverage(files, invalid)

    def test_zero_entry_and_bad_ranges(self):
        self.assertTrue(coffea_coverage.exact_coverage([dict(url="/empty.root", entries=0)], [])["complete"])
        files = [dict(url="/input.root", entries=3)]
        for start, stop, entries in ((0, 0, 0), (-1, 3, 4), (0, 4, 4), (0, 3, True), (0, 3, 2)):
            with self.subTest(start=start, stop=stop), self.assertRaises(ValueError):
                coffea_coverage.exact_coverage(files, [dict(filename="/input.root", start=start, stop=stop, entries=entries)])

    def test_metadata_wrapper_preserves_physics(self):
        class Events:
            metadata = dict(filename="/input.root", entrystart=3, entrystop=6)
            def __len__(self):
                return 3
        class Inner:
            def process(self, events):
                return dict(counts={"input": len(events)}, physics="unchanged")
        payload = coffea_coverage.process_with_ranges(Inner(), Events())
        self.assertEqual(payload["physics"], "unchanged")
        self.assertEqual(payload["actual_chunks"], [dict(filename="/input.root", start=3, stop=6, entries=3)])

    def test_describe_never_calls_runner(self):
        # Forbid array runtimes during planning even when a different test imported one.
        blocked_imports = patch.dict(sys.modules, dict.fromkeys(("ROOT", "coffea", "awkward", "numpy")))
        blocked_imports.start()
        self.addCleanup(blocked_imports.stop)
        with patch.object(sys, "argv", ["coffea_coverage.py"]), redirect_stdout(io.StringIO()), patch.object(coffea_coverage, "run") as run:
            self.assertEqual(coffea_coverage.main(), 0)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
