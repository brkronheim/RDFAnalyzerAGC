"""Exclusive counts avoid inclusive ancestor/recursive double counting."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from analyze_histogram_profile import exclusive_costs


class ExclusiveInstructionTests(unittest.TestCase):
    def test_call_edges_are_excluded_and_later_self_costs_are_retained(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'profile'
            path.write_text('positions: line\nevents: Ir\nsummary: 0\nob=(1) library\n'
                'fn=(1) parent\n0 5\ncfn=(2) child\ncalls=2 0\n0 12\n0 3\n'
                'fn=(2)\n0 12\ntotals: 20\n')
            costs=exclusive_costs(path)
            self.assertEqual(costs[('library','parent')],8)
            self.assertEqual(costs[('library','child')],12)

    def test_recursion_does_not_add_an_inclusive_edge_to_program_total(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'profile'
            path.write_text('positions: line\nevents: Ir\nob=library\nfn=(1) recursive\n0 5\n'
                'cfn=(1)\ncalls=3 0\n0 15\ntotals: 5\n')
            self.assertEqual(sum(exclusive_costs(path).values()),5)
            path.write_text(path.read_text().replace('totals: 5','totals: 20'))
            with self.assertRaisesRegex(ValueError,'accounting differs'):exclusive_costs(path)


if __name__=='__main__':unittest.main()
