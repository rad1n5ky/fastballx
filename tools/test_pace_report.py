r"""Run with .venv\Scripts\python.exe -B -I tools/test_pace_report.py."""

from contextlib import redirect_stdout
import io
from pathlib import Path
import runpy
import unittest


REPORT = runpy.run_path(str(Path(__file__).with_name("pace_report.py")))


class MemoryFile:
    def __init__(self, data):
        self.data = data

    def open(self, **_kwargs):
        return io.StringIO(self.data)


class PaceReportTest(unittest.TestCase):
    def test_intervals_timing_and_missing_markers(self):
        fields = ",".join(REPORT["PACE_FIELDS"])
        pace = MemoryFile(
            f"{fields}\n"
            "10000,0,0,1000,0,0,0,0,0\n"
            "30000,28000,9000,21000,13000,4000,4000,9500,2\n"
            "50000,0,0,21000,0,0,0,0,0\n"
            "truncated\n"
            "90000,0,0,0,0,0,0,0,0\n"
        )
        frames, skipped = REPORT["read_frames"](pace)
        self.assertEqual(skipped, 1)
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[0], (10000, 30000, {
            "frame interval": 20000, "done wait": 13000, "CP latency": 19000,
            "game submit cadence": 20000, "GPU busy": 4000, "GPU idle": 4000,
            "GPU starved": 9500,
        }))
        self.assertEqual(frames[1][2], {"frame interval": 20000, "done wait": 0})

    def test_split_and_merge_waits_across_frames(self):
        waits, skipped = REPORT["read_waits"](MemoryFile(
            'begin_us,end_us,tid,name\n0,15,42,"agc,done"\n12,25,42,"agc,done"\n'
            '40,50,42,"agc,done"\n60,55,42,bad\n'
        ))
        frames = [(10, 20, {}), (20, 30, {}), (35, 40, {}), (45, 50, {})]
        self.assertEqual(skipped, 1)
        self.assertEqual(REPORT["wait_by_frame"](frames, waits[42, "agc,done"]),
                         {0: 10, 1: 5, 3: 5})

    def test_percentiles_and_verdict(self):
        self.assertEqual(REPORT["percentiles"]([100, 0]), [50, 95, 99])
        frame = (10000, 30000, {"frame interval": 20000, "done wait": 0, "GPU busy": 19000})
        self.assertIn("GPU work", REPORT["verdict"]([frame] * 40))
        self.assertIn("not enough GPU", REPORT["verdict"]([
            (10000, 30000, {"frame interval": 20000, "done wait": 0})
        ] * 40))

    def test_real_log_formats(self):
        output = io.StringIO()
        with redirect_stdout(output):
            REPORT["stdout_report"](MemoryFile(
                "CpGaps 10s: frames 100 wall 30.00 ms/frame | commit 12.00 (100/f) "
                "| gap 18.00 = disp.other 4.250 (100.0/f) gpuwait.other 2.000 (1.0/f) loop 1.250 "
                "| in commit: disp.other 5.000 | drains/f: write 0.00\n"
                "Kyty fault cost: last 10 s, 13.6 fps: 17 faults/frame at 158.8 us in the handler "
                "(2.62 ms/frame); protect 31 calls/frame at 243.6 us (73 pages/call); unprotect "
                "17 calls/frame at 69.6 us (141 pages/call); model 184.8 us/fault\n"
                "FaultMap 10.0 s, 100 frames (10.0 fps): first window\n"
                "FaultMap 10.0 s, 100 frames (10.0 fps): second window\n"
                "FaultMap   cp faults: 1.00 ms/frame in handler\n"
            ))
        report = output.getvalue()
        self.assertRegex(report, r"outside commit: disp\.other\s+4\.25")
        self.assertRegex(report, r"outside commit: gpuwait\.other\s+2\.00")
        self.assertRegex(report, r"inside commit: disp\.other\s+5\.00")
        self.assertRegex(report, r"combined \(upper bound\)\s+11\.35")
        self.assertIn("second window", report)
        self.assertNotIn("first window", report)


if __name__ == "__main__":
    unittest.main()
