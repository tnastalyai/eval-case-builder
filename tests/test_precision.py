"""Simulation test for detectable_difference and a check of wilson_interval.

The simulation is the arbiter. It draws paired pass/fail outcomes for two
versions, runs an exact two-sided McNemar test written here independently of
caselib, and checks that the difference caselib returns is detected with the
stated power.
"""

import math
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "eval-case-builder" / "scripts"))

import caselib  # noqa: E402

RUNS = 4000        # standard error of the empirical power is about 0.006
TOLERANCE = 0.03   # about 4.5 standard errors, plus room for the bisection step


def mcnemar_p(wins, losses):
    """Exact two-sided McNemar p-value from the two discordant counts."""
    d = wins + losses
    if d == 0:
        return 1.0
    tail = sum(math.comb(d, k) for k in range(max(wins, losses), d + 1)) / 2 ** d
    return min(1.0, 2 * tail)


def empirical_power(n, delta, discordant, rng, alpha=0.05):
    """Share of simulated experiments in which the test rejects."""
    p_win = (discordant + delta) / 2   # new version passes, old fails
    p_loss = (discordant - delta) / 2  # old version passes, new fails
    rejected = 0
    for _ in range(RUNS):
        wins = losses = 0
        for _ in range(n):
            u = rng.random()
            if u < p_win:
                wins += 1
            elif u < p_win + p_loss:
                losses += 1
        rejected += mcnemar_p(wins, losses) <= alpha
    return rejected / RUNS


def starting_formula(n, discordant):
    """The derivation the design started from: n = 7.85 * (psi - delta^2) / delta^2."""
    return math.sqrt(7.85 * discordant / (n + 7.85))


class DetectableDifference(unittest.TestCase):
    def test_simulated_power_is_close_to_the_stated_power(self):
        rng = random.Random(20261129)
        for n, discordant in ((30, 0.5), (50, 0.2), (100, 0.2), (300, 0.2)):
            with self.subTest(n=n, discordant=discordant):
                delta = caselib.detectable_difference(n, discordant)
                self.assertIsNotNone(delta)
                self.assertLessEqual(delta, discordant)
                self.assertAlmostEqual(empirical_power(n, delta, discordant, rng), 0.8, delta=TOLERANCE)

    def test_another_power_and_alpha(self):
        rng = random.Random(7)
        delta = caselib.detectable_difference(100, 0.3, power=0.9, alpha=0.1)
        self.assertAlmostEqual(empirical_power(100, delta, 0.3, rng, alpha=0.1), 0.9, delta=TOLERANCE)

    def test_starting_formula_is_too_optimistic(self):
        # Recorded so the reason for the numeric search stays visible: at the
        # difference the closed formula gives, the exact test has less than
        # 80% power, so the returned difference is larger than the formula's.
        rng = random.Random(1)
        delta = starting_formula(100, 0.2)
        self.assertLess(empirical_power(100, delta, 0.2, rng), 0.8 - TOLERANCE)
        self.assertGreater(caselib.detectable_difference(100, 0.2), delta)

    def test_none_when_no_difference_can_be_detected(self):
        # With 20% disagreement, 30 cases cannot reach 80% power even when
        # every disagreement favours the same version.
        self.assertIsNone(caselib.detectable_difference(30))
        self.assertLess(empirical_power(30, 0.2, 0.2, random.Random(3)), 0.8 - TOLERANCE)
        for n in (0, 1, 5):
            self.assertIsNone(caselib.detectable_difference(n))

    def test_more_cases_detect_smaller_differences(self):
        deltas = [caselib.detectable_difference(n) for n in (50, 100, 300, 1000)]
        self.assertEqual(deltas, sorted(deltas, reverse=True))
        self.assertGreater(caselib.detectable_difference(100, 0.4), caselib.detectable_difference(100, 0.2))

    def test_power_function(self):
        # With no difference the test rejects in 2.94% of experiments (computed
        # by full enumeration, independently of caselib): below 5% because the
        # exact test is conservative, and twice what one tail alone gives.
        self.assertAlmostEqual(caselib.mcnemar_power(100, 0.0, 0.2), 0.0294, places=3)
        self.assertAlmostEqual(empirical_power(100, 0.0, 0.2, random.Random(11)), 0.0294, delta=0.01)
        self.assertLessEqual(caselib.mcnemar_power(100, 0.0, 0.2), 0.05)
        self.assertAlmostEqual(caselib.mcnemar_power(100, 0.2, 0.2), 1.0, places=3)
        self.assertEqual(caselib.mcnemar_power(0, 0.1), 0.0)

    def test_two_sided(self):
        # A difference in favour of the old version is detected as often as
        # the same difference in favour of the new one.
        for n, delta, discordant in ((100, 0.1, 0.2), (60, 0.15, 0.3), (40, 0.3, 0.3)):
            with self.subTest(n=n, delta=delta):
                power = caselib.mcnemar_power(n, delta, discordant)
                self.assertGreater(power, 0.3)
                self.assertAlmostEqual(caselib.mcnemar_power(n, -delta, discordant), power, places=9)

    def test_bad_arguments(self):
        for arguments in ((100, 0.0), (100, 1.5), (100, 0.2, 1.0), (100, 0.2, 0.8, 0.0)):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                caselib.detectable_difference(*arguments)


class WilsonInterval(unittest.TestCase):
    def test_known_value(self):
        low, high = caselib.wilson_interval(8, 10)
        self.assertAlmostEqual(low, 0.4902, places=4)
        self.assertAlmostEqual(high, 0.9433, places=4)

    def test_edges(self):
        self.assertEqual(caselib.wilson_interval(0, 0), (0.0, 1.0))
        low, high = caselib.wilson_interval(0, 20)
        self.assertEqual(low, 0.0)
        self.assertAlmostEqual(high, 0.1611, places=4)
        low, high = caselib.wilson_interval(20, 20)
        self.assertAlmostEqual(low, 1 - 0.1611, places=4)
        self.assertAlmostEqual(high, 1.0)

    def test_wider_at_higher_confidence(self):
        narrow = caselib.wilson_interval(50, 100)
        wide = caselib.wilson_interval(50, 100, alpha=0.01)
        self.assertLess(wide[0], narrow[0])
        self.assertGreater(wide[1], narrow[1])


if __name__ == "__main__":
    unittest.main()
