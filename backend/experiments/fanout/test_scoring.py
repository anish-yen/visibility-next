import unittest
from itertools import product, permutations
from scoring import compare, decision, replay

PANEL = [(f"q{i}", "mock") for i in range(5)]


class ScoringTests(unittest.TestCase):
    def test_timeout(self):
        before = dict(zip(PANEL, [True, True, False, False, False]))
        partial = dict(list(before.items())[:3])
        self.assertEqual(compare(PANEL, before, partial),
                         dict(pairs=3, planned=5, before=2/3, after=2/3))
        self.assertEqual(decision(PANEL, partial), "unresolved")
        self.assertIsNone(compare(PANEL, before, {})["after"])

    def test_all_partial_panels(self):
        for values in product([None, True, False], repeat=5):
            unknown = [i for i, v in enumerate(values) if v is None]
            possible = {sum(v is True for v in values)+sum(fill) >= 3
                        for fill in product([True, False], repeat=len(unknown))}
            expected = "unresolved" if len(possible)>1 else ("met" if True in possible else "missed")
            self.assertEqual(decision(PANEL, dict(zip(PANEL, values))), expected)

    def test_all_orders(self):
        for n in range(6):
            truth = dict(zip(PANEL, [i < n for i in range(5)]))
            for order in permutations(range(5)):
                trace = replay(PANEL, truth, order)
                prefix = {PANEL[i]: truth[PANEL[i]] for i in order[:trace['safe_at']]}
                self.assertEqual(decision(PANEL, prefix), 'met' if n >= 3 else 'missed')
