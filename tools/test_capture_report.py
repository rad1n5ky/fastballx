"""Run with py -3 -I tools/test_capture_report.py."""
import io
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path


report = runpy.run_path(str(Path(__file__).with_name("capture_report.py")))


class CaptureReportTest(unittest.TestCase):
    def test_compute_segments_keep_mixed_shaders_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "gpuops"
            directory.mkdir()
            (directory / "gpuops-summary.csv").write_text(
                "capture,flip,section,key,count,gpu_ns\n"
                "0,10,totals,pass_stamps,1,\n0,10,scope,segment.compute,2,3000000\n"
                "0,10,frame,0,1,1500000\n0,10,frame,1,1,1500000\n"
                "1,20,totals,pass_stamps,0,\n1,20,frame,0,1,8000000\n"
                "2,30,totals,pass_stamps,1,\n2,30,scope,segment.compute,2,5000000\n"
                "2,30,frame,0,1,5000000\n")
            header = "category,site,shaders,delta_ns\n"
            (directory / "gpuops-10.csv").write_text(
                header + "dispatch,dispatch,A,\ndispatch,dispatch,B,\ndispatch,dispatch,A,\n"
                "segment,segment.compute,,2000000\ndispatch,emulator,X,\nsegment,segment.emulator,,200\n"
                "dispatch,dispatch,A,\nsegment,segment.compute,,1000000\n")
            (directory / "gpuops-30.csv").write_text(
                header + "dispatch,dispatch,C,\nsegment,segment.compute,,4000000\n")
            with redirect_stdout(io.StringIO()) as output:
                report["gpu_passes"](directory.parent, 10)
            text = output.getvalue()
            self.assertIn("by shader set, 2 pass-stamped frames", text)
            self.assertRegex(text, r"1\.000 ms\s+x\s*1\.5  A \+ B")
            self.assertRegex(text, r"0\.500 ms\s+x\s*0\.5  A\n")

    def test_budget_and_rate_on_two_vblank_frames(self):
        frames = [dict(interval=32, start=start, end=start + 32000, vblanks=2,
                       excluded=excluded, gpu_busy=8, game=30)
                  for start, excluded in [(0, False), (32000, True), (64000, False)]]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "cp-frames.csv").write_text("wall_us,idle,blocked\n29000,1000,0\n")
            with redirect_stdout(io.StringIO()) as output:
                report["frame_times"](frames, 48)
                report["verdict"](folder, frames)
            self.assertIn("31.2 fps", output.getvalue())
            self.assertIn("frame budget 16.0 ms", output.getvalue())
            self.assertIn("command processor exceeds one vblank", output.getvalue())

    def test_single_lockstep_read_in_a_capture_ended_early(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "lockstep-reads.csv").write_text(
                "t_us,what,address,mark_source,mark_overlaps_read,mark_begin,mark_end,mark_age_ms\n"
                "5000000,pairs,0x1000,unknown,0,0x0,0x0,0\n")
            frames = [{"start": 100000, "end": 9900000}]
            waits = [{"name": "marker:capture-start", "begin_us": 1000},
                     {"name": "marker:capture-end", "begin_us": 10001000}]
            with redirect_stdout(io.StringIO()) as output:
                report["lockstep_reads"](folder, 10, waits, frames)
                report["lockstep_reads"](folder, 10, [], frames)
            self.assertIn("0.10/s over 10.0 s", output.getvalue())
            self.assertIn("0.10/s over 9.8 s", output.getvalue())


if __name__ == "__main__":
    unittest.main()
