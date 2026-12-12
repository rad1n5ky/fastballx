"""Run with py -3 -I tools/test_live_ab.py."""

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import runpy
import unittest


LIVE = runpy.run_path(str(Path(__file__).with_name("live_ab.py")))


class BalancedTest(unittest.TestCase):
    def setUp(self):
        self.rows = []
        wall, cp = 0, 0
        schedule = LIVE["balanced_schedule"](["C", "B", "A"])
        for i, state in enumerate(schedule):
            self.rows.append((i * 50, wall, cp, None, state))
            # Each successive block gets slower. The two discarded slots are outliers.
            drift = 200 if i in (0, 19) else (i - 1) // 3
            duration = 50_000 * ({"C": 18, "B": 19, "A": 20}[state] + drift)
            wall += duration
            cp += duration - 50_000
        self.rows.append((1000, wall, cp, None, "A"))

    def test_within_block_changes(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(LIVE["report_blocks"](self.rows, "A", 12), 0)
        self.assertIn("A: 44.44 FPS", out.getvalue())
        self.assertIn("median change -2.000 ms, CP -2.000 ms, faster in 6/6", out.getvalue())
        self.assertIn("C vs B, median change -1.000 ms", out.getvalue())

    def test_incomplete_or_repeated_order(self):
        with redirect_stderr(io.StringIO()):
            report = LIVE["report_blocks"]
            self.assertEqual(report(self.rows[:-1], "A", 12), 1)
            self.assertEqual(report(self.rows, "A", 51), 1)
            for i in (1, 2, 3):
                self.rows[i + 3] = (*self.rows[i + 3][:-1], self.rows[i][-1])
            self.assertEqual(report(self.rows, "A", 12), 1)


if __name__ == "__main__":
    unittest.main()
