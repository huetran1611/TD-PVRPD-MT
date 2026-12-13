import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run_vi_experiment as vi


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name)
        self.case = vi.Case("50.10.1", 1, 1, None, None)
        self.path = self.output / (vi._case_stem(self.case, 1) + ".json")
        self.snapshot = dict(
            objective=120, best_bound=90, solution_source="checkpoint", solution_available=True,
            solution={"truck": [{"arcs": [[0, 1], [1, 0]]}], "drone": []},
        )

    def interrupt(self, rss, saved=True):
        if saved:
            vi._write_json(self.path.with_suffix(".checkpoint.json"), self.snapshot)
        with patch.object(vi.multiprocessing, "get_context") as context, \
                patch.object(vi, "_process_rss_mib", return_value=(rss, rss)), \
                patch.dict(os.environ, {"MILP_STOP_AT": "1"}), \
                patch.object(vi.time, "monotonic", side_effect=range(0, 1000, 65)):
            worker = context.return_value.Process.return_value
            worker.is_alive.return_value = True
            worker.exitcode = -9
            record = vi._monitor_worker(self.case, 1, self.output, None, 17700, 8192, "nodes")
            worker.terminate.assert_called_once()
            context.return_value.Event.return_value.set.assert_called_once()
        self.assertEqual(json.loads(self.path.read_text()), record)
        vi._write_summary(self.output, [record])
        with (self.output / "summary.csv").open(encoding="utf-8-sig") as stream:
            return next(csv.DictReader(stream))

    def test_timeout_and_memory_kill(self):
        for rss, status in [(100, "time limit reached"), (7680, "memory soft limit"),
                            (8192, "memory limit exceeded")]:
            with self.subTest(status=status):
                self.path.unlink(missing_ok=True)
                row = self.interrupt(rss)
                self.assertEqual(row["status"], status)
                self.assertEqual(row["solution_source"], "checkpoint")
                self.assertEqual(row["objective"], "120")
                self.assertAlmostEqual(float(row["relative_gap"]), 0.25)
                self.assertEqual(json.loads(row["solution"]), self.snapshot["solution"])

    def test_timeout_before_first_incumbent(self):
        row = self.interrupt(100, saved=False)
        self.assertEqual(row["solution_available"], "False")
        self.assertEqual(row["objective"], "")

    def test_better_final_solution_wins(self):
        vi._write_json(self.path.with_suffix(".checkpoint.json"), self.snapshot)
        result = dict(self.snapshot, version=1, objective=100, solution_source="solver")
        vi._recover_solution(result, self.path)
        self.assertEqual(result["objective"], 100)
        self.assertEqual(result["solution_source"], "solver")

    def test_v2_keeps_heuristic_separate_from_incumbent(self):
        path = self.output / (vi._case_stem(self.case, 2) + ".json")
        start = path.with_suffix(".initial.json")
        vi._write_json(start, dict(objective=140, v4_start_feasible=True, routes={}))
        result = vi._recover_solution(vi.task_record(self.case, 2), path)
        self.assertEqual(result["start_file"], start.name)
        self.assertEqual(result["start_objective"], 140)
        self.assertFalse(result["solution_available"])
        self.assertIsNone(result["objective"])
        vi._write_json(path.with_suffix(".checkpoint.json"), self.snapshot)
        vi._recover_solution(result, path)
        self.assertEqual(result["objective"], 120)
        self.assertEqual(result["start_objective"], 140)
        self.assertEqual(result["solution_source"], "checkpoint")
