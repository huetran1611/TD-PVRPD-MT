"""Run VI1–VI3 with starts from MILP.xlsx or from the C++ v4 constructor."""

from __future__ import annotations

import argparse
import csv
import json
import math
import multiprocessing
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config_edge_sample.json"
INSTANCES = HERE / "instance_time_dependent"
V4_SOURCE = HERE.parent / "src_v4"
WARM_LIMIT_SECONDS = 600
LONG_LIMIT_SECONDS = 18000
ROUTE_PATTERN = re.compile(r"(Truck|Drone)\s+(\d+),\s*trip\s+(\d+):\s*(.*)", re.IGNORECASE)
SUMMARY_FIELDS = (
    "version", "instance", "trucks", "drones", "time_limit_sec",
    "memory_limit_mib", "peak_rss_mib",
    "start_source", "start_objective", "status", "solution", "objective", "best_bound", "result",
    "solution_available", "solution_source", "relative_gap", "v4_start_feasible", "start_file",
)


@dataclass
class Case:
    instance: str
    trucks: int
    drones: int
    workbook_objective: float | None
    workbook_routes: dict | None


def _workbook_rows(path):
    with ZipFile(path) as xlsx:
        workbook = ET.fromstring(xlsx.read("xl/workbook.xml"))
        relationships = ET.fromstring(xlsx.read("xl/_rels/workbook.xml.rels"))
        sheet = next((s for s in workbook.findall(".//{*}sheet") if s.get("name") == "MILP"), None)
        if sheet is None:
            raise ValueError("Workbook must contain a sheet named MILP")
        relationship_id = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        target = next(r.get("Target") for r in relationships if r.get("Id") == relationship_id)
        sheet_path = target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
        table = ET.fromstring(xlsx.read(sheet_path))
        shared = []
        if "xl/sharedStrings.xml" in xlsx.namelist():
            shared = ["".join(t.text or "" for t in s.findall(".//{*}t"))
                      for s in ET.fromstring(xlsx.read("xl/sharedStrings.xml"))]

    headers = {}
    for row in table.findall(".//{*}row"):
        values = {}
        for cell in row.findall("{*}c"):
            column = cell.attrib["r"].rstrip("0123456789")
            value = cell.findtext("{*}v", default="")
            if cell.get("t") == "s":
                value = shared[int(value)]
            elif cell.get("t") == "inlineStr":
                value = "".join(t.text or "" for t in cell.findall(".//{*}t"))
            values[column] = value.strip()
        if not headers and values:
            headers = values
            required = {"instance", "number_truck", "number_drone", "solution", "truck_trip", "drone_trip"}
            if not required.issubset(headers.values()):
                raise ValueError("Sheet MILP is missing expected instance, fleet, solution or route columns")
        elif headers and values:
            yield {name: values.get(column, "") for column, name in headers.items()}


def _parse_routes(text, kind, fleet_count):
    numbered_trips = [{} for _ in range(fleet_count)]
    for line in text.splitlines():
        if not line.strip():
            continue
        match = ROUTE_PATTERN.fullmatch(line.strip())
        if match is None or match[1].lower() != kind:
            raise ValueError(f"Invalid {kind} trip in workbook: {line}")
        vehicle, trip = int(match[2]), int(match[3])
        if vehicle >= fleet_count or trip < 1 or trip in numbered_trips[vehicle]:
            raise ValueError(f"Invalid vehicle or duplicate trip in workbook: {line}")
        numbered_trips[vehicle][trip] = [int(node) for node in re.split(r"\s*(?:\u2192|->)\s*", match[4])]

    # Preserve the stored order even when the original report skips trip numbers.
    return [[trips[trip] for trip in sorted(trips)] for trips in numbered_trips]


def read_cases(workbook):
    cases = {}
    for row in _workbook_rows(workbook):
        name = row.get("instance")
        if not name:
            continue
        name = name.removesuffix(".txt")
        if not re.fullmatch(r"\d+\.\d+\.\d+", name):
            raise ValueError(f"Invalid instance name: {name}")
        trucks, drones = int(row["number_truck"]), int(row["number_drone"])
        key = (name, trucks, drones)
        if min(trucks, drones) < 0 or trucks + drones == 0 or key in cases:
            raise ValueError(f"Invalid or duplicate configuration: {key}")
        objective = float(row["solution"]) if row["solution"] else None
        if objective is not None and not math.isfinite(objective):
            raise ValueError(f"Non-finite workbook objective for {key}")
        routes = None
        if row["truck_trip"] or row["drone_trip"]:
            routes = {
                "truck": _parse_routes(row["truck_trip"], "truck", trucks),
                "drone": _parse_routes(row["drone_trip"], "drone", drones),
            }
        elif objective is not None:
            raise ValueError(f"Workbook objective for {key} has no routes to use as MIP start")
        cases[key] = Case(name, trucks, drones, objective, routes)
    return list(cases.values())


def select_cases(workbook, customer_count):
    cases = read_cases(workbook)
    if customer_count is None:
        return cases

    saved = {(case.instance, case.trucks, case.drones): case for case in cases}
    pattern = re.compile(rf"{customer_count}\.\d+\.\d+\.txt")
    instances = sorted(
        path.stem for path in INSTANCES.glob(f"{customer_count}.*.txt")
        if path.is_file() and pattern.fullmatch(path.name)
    )
    selected = []
    for instance in instances:
        for trucks, drones in ((1, 1), (2, 2)):
            key = (instance, trucks, drones)
            selected.append(saved.get(key) or Case(instance, trucks, drones, None, None))
    return selected


def export_initial(executable, instance, case):
    run = subprocess.run(
        [str(executable), str(instance), str(case.trucks), str(case.drones)],
        capture_output=True, text=True, check=False,
    )
    if run.returncode:
        raise RuntimeError(run.stderr.strip() or f"v4 constructor exited with code {run.returncode}")
    routes = {"truck": [[] for _ in range(case.trucks)], "drone": [[] for _ in range(case.drones)]}
    objective = None
    feasible = None
    for line in run.stdout.splitlines():
        fields = line.split()
        if not fields:
            continue
        if fields[0] == "INITIAL":
            objective, feasible = float(fields[1]), fields[2] == "1"
        elif fields[0] in routes:
            routes[fields[0]][int(fields[1])].append([int(node) for node in fields[2:]])
    if objective is None:
        raise ValueError("The v4 constructor did not emit an initial solution")
    return routes, objective, feasible


def _write_json(path, result):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def task_record(case, version, time_limit_cap=None):
    source = "v4_init" if version == 2 else "MILP.xlsx" if case.workbook_routes else None
    limit = WARM_LIMIT_SECONDS if version == 1 and source else LONG_LIMIT_SECONDS
    if time_limit_cap is not None:
        limit = min(limit, time_limit_cap)
    return dict(
        version=version, instance=case.instance, trucks=case.trucks, drones=case.drones,
        time_limit_sec=limit, start_source=source,
        start_objective=case.workbook_objective if version == 1 else None,
        status="error", solution=None, objective=None, best_bound=None,
        solution_available=False, solution_source=None, relative_gap=None,
    )


def _case_stem(case, version):
    return f"v{version}_{case.instance}_{case.trucks}truck_{case.drones}drone"


def _solution_fields(solved, source):
    available = solved["solution_available"]
    return dict(
        objective=solved["objective_Cmax"], solution_available=available,
        solution_source=source if available else None,
        solution={"truck": solved["routes_tech"], "drone": solved["routes_drone"]} if available else None,
        total_wait_time=solved["total_wait_time"], extraction_warnings=solved["extraction_warnings"],
    )


def _recover_solution(record, result_path):
    # The heuristic start is useful even if the worker dies during model construction.
    # Only CPLEX-confirmed incumbents belong in the MILP objective and solution fields.
    initial = result_path.with_suffix(".initial.json")
    if record["version"] == 2 and initial.is_file():
        start = json.loads(initial.read_text(encoding="utf-8"))
        record.update(start_file=initial.name, start_objective=start["objective"],
                      v4_start_feasible=start["v4_start_feasible"])
    checkpoint = result_path.with_suffix(".checkpoint.json")
    if checkpoint.is_file():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        if record["objective"] is None or saved["objective"] < record["objective"]:
            bound = record.get("best_bound")
            record.update(saved)
            if bound is not None:
                record["best_bound"] = bound
    obj, bound = record["objective"], record["best_bound"]
    if obj is not None and bound is not None and bound <= obj + 1e-6:
        record["relative_gap"] = max(0, obj - bound) / (abs(obj) + 1e-10)
    return record


def _run_case(case, version, output, initializer, time_limit_cap=None, stop_requested=None, solve_started=None,
              *, node_dir=None):
    from mssvtde_solver_edge_time import solve

    record = task_record(case, version, time_limit_cap)
    stem = _case_stem(case, version)
    result_path = output / f"{stem}.json"
    log_path = output / f"{stem}.log"
    record["result"] = result_path.name

    def save_checkpoint(solved, bound, elapsed):
        snapshot = _solution_fields(solved, "checkpoint")
        snapshot.update(best_bound=bound, checkpoint_time_sec=elapsed)
        _write_json(result_path.with_suffix(".checkpoint.json"), snapshot)
        print(f"{stem}: saved incumbent {snapshot['objective']}", flush=True)

    try:
        with log_path.open("w", encoding="utf-8") as log:
            instance = INSTANCES / (case.instance + ".txt")
            start = case.workbook_routes
            if version == 2:
                start, record["start_objective"], record["v4_start_feasible"] = export_initial(initializer, instance, case)
                _write_json(result_path.with_suffix(".initial.json"), {
                    "instance": case.instance, "trucks": case.trucks, "drones": case.drones,
                    "source": "v4_init", "objective": record["start_objective"],
                    "v4_start_feasible": record["v4_start_feasible"], "routes": start,
                })
            # WorkMem controls when to spill compressed nodes, not total process RSS.
            node_options = dict(cplex_workmem_mb=1024, cplex_nodefile=3, cplex_workdir=node_dir) if node_dir else {}
            solved = solve(
                str(output / CONFIG.name), str(instance), time_limit=record["time_limit_sec"],
                cplex_threads=1, verbose=log, valid_inequalities=True, mip_start_routes=start,
                truck_count=case.trucks, drone_count=case.drones,
                stop_requested=stop_requested, solve_started=solve_started,
                checkpoint=save_checkpoint,
                **node_options,
            )
        details = solved["solve_details"]
        status = solved["status"]
        if status.startswith("JobSolveStatus.") or status == "None":
            status = details.get("status") or status
        record.update(
            status=status, best_bound=solved["best_bound"], solve_time_sec=solved["solve_time_sec"],
            **_solution_fields(solved, "solver"),
            peak_rss_mib=solved.get("memory_end_mb", {}).get("peak_rss_mb"),
        )
    except Exception as error:
        record["error"] = f"{type(error).__name__}: {error}"
    _recover_solution(record, result_path)
    _write_json(result_path, record)
    return record


def _process_rss_mib(pid):
    peak = current = 0.0
    try:
        with Path(f"/proc/{pid}/status").open(encoding="ascii", errors="replace") as status:
            for line in status:
                if line.startswith("VmHWM:"):
                    peak = int(line.split()[1]) / 1024
                elif line.startswith("VmRSS:"):
                    current = int(line.split()[1]) / 1024
                    break
    except (FileNotFoundError, ProcessLookupError):
        pass
    return current, max(current, peak)


def _run_case_with_memory_limit(case, version, output, initializer, time_limit_cap, *, memory_limit_mib):
    # Keep node files outside uploaded results and clean up even after a forced stop.
    with tempfile.TemporaryDirectory(prefix="cplex-nodes-") as node_dir:
        return _monitor_worker(case, version, output, initializer, time_limit_cap, memory_limit_mib, node_dir)


def _monitor_worker(case, version, output, initializer, time_limit_cap, memory_limit_mib, node_dir):
    context = multiprocessing.get_context("spawn")
    stop_requested = context.Event()
    solve_started = context.Event()
    worker = context.Process(
        target=_run_case,
        args=(case, version, output, initializer, time_limit_cap, stop_requested, solve_started),
        kwargs={"node_dir": node_dir},
    )
    peak_rss = 0.0
    stop_at = None
    reason = None
    soft_memory = memory_limit_mib * 15 / 16
    limit = task_record(case, version, time_limit_cap)["time_limit_sec"]
    # The workflow deadline also covers model construction and preprocessing.
    deadline = math.inf
    if "MILP_STOP_AT" in os.environ:
        deadline = time.monotonic() + (float(os.environ["MILP_STOP_AT"]) - time.time())
    solve_deadline = None
    worker.start()
    next_report = time.monotonic() + 60
    try:
        while worker.is_alive():
            current, peak = _process_rss_mib(worker.pid)
            peak_rss = max(peak_rss, peak)
            if time.monotonic() >= next_report:
                print(f"{_case_stem(case, version)}: RSS {current:.1f} MiB, "
                      f"peak {peak_rss:.1f} MiB, limit {memory_limit_mib} MiB", flush=True)
                next_report = time.monotonic() + 60
            now = time.monotonic()
            if solve_started.is_set() and solve_deadline is None:
                solve_deadline = now + limit + 5
            if stop_at is None:
                if peak_rss >= soft_memory:
                    reason = "memory limit exceeded" if peak_rss >= memory_limit_mib else "memory soft limit"
                elif now >= deadline or (solve_deadline is not None and now >= solve_deadline):
                    reason = "time limit reached"
                if reason:
                    stop_at = now
                    stop_requested.set()
                    print(f"{_case_stem(case, version)}: {reason}, peak {peak_rss:.1f} MiB", flush=True)
            if peak_rss >= memory_limit_mib or (stop_at is not None and now - stop_at >= 60):
                break
            worker.join(timeout=0.25)
    finally:
        if worker.is_alive():
            worker.terminate()
            worker.join(timeout=2)
            if worker.is_alive():
                worker.kill()
        worker.join()
        exitcode = worker.exitcode
        worker.close()

    result_path = output / f"{_case_stem(case, version)}.json"
    if result_path.is_file():
        record = json.loads(result_path.read_text(encoding="utf-8"))
    else:
        record = task_record(case, version, time_limit_cap)
        record["result"] = result_path.name
        if stop_at is None:
            record["error"] = f"MILP worker exited with code {exitcode} before writing a result"
    peak_rss = max(peak_rss, record.get("peak_rss_mib") or 0.0)
    if reason or peak_rss >= memory_limit_mib:
        if result_path.is_file():
            record["solver_status"] = record["status"]
        record["status"] = "memory limit exceeded" if peak_rss >= memory_limit_mib else reason
    record.update(memory_limit_mib=memory_limit_mib, peak_rss_mib=round(peak_rss, 3))
    _recover_solution(record, result_path)
    _write_json(result_path, record)
    return record


def _write_summary(output, results):
    temporary = output / "summary.tmp"
    with temporary.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=SUMMARY_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in sorted(results, key=lambda r: (r["version"], r["instance"], r["trucks"], r["drones"])):
            writer.writerow({**row, "solution": json.dumps(row["solution"], separators=(",", ":"))
                              if row["solution"] is not None else None})
    temporary.replace(output / "summary.csv")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, default=HERE.parent / "MILP.xlsx")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--version", choices=["1", "2", "both"], default="both")
    parser.add_argument("--customer-count", type=int, help="Select this instance size with fleets (1,1) and (2,2)")
    parser.add_argument("--instance", action="append", help="Filter the selected instances by name")
    parser.add_argument("--trucks", type=int, help="Filter the selected configurations by truck count")
    parser.add_argument("--drones", type=int, help="Filter the selected configurations by drone count")
    parser.add_argument("--time-limit-cap", type=int, help="Optional CPLEX limit in seconds below the experiment limits")
    parser.add_argument("--memory-limit-mib", type=int, help="Stop a Linux solver worker at this peak RSS (MiB)")
    parser.add_argument("--v4-source", type=Path, default=V4_SOURCE)
    parser.add_argument("--compiler", default="g++")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="Validate the workbook and print the run counts")
    mode.add_argument("--matrix", action="store_true", help="Emit the GitHub Actions matrix as JSON")
    args = parser.parse_args()

    if args.customer_count is not None and args.customer_count <= 0:
        parser.error("--customer-count must be positive")

    cases = select_cases(args.workbook, args.customer_count)
    if args.instance:
        cases = [case for case in cases if case.instance in args.instance]
        if set(args.instance) != {case.instance for case in cases}:
            parser.error("An --instance value was not found in the selected dataset")
    if args.trucks is not None:
        cases = [case for case in cases if case.trucks == args.trucks]
    if args.drones is not None:
        cases = [case for case in cases if case.drones == args.drones]
    if args.time_limit_cap is not None and args.time_limit_cap <= 0:
        parser.error("--time-limit-cap must be positive")
    if args.memory_limit_mib is not None:
        if args.memory_limit_mib <= 0 or not Path("/proc/self/status").is_file():
            parser.error("--memory-limit-mib requires a positive limit and Linux /proc")
    if not cases:
        parser.error("No configurations to run")
    for name in {case.instance for case in cases}:
        for suffix in (".txt", ".vmax_ij.txt", ".theta_ijl.txt"):
            path = INSTANCES / (name + suffix)
            if not path.is_file():
                parser.error(f"Missing input {path}")

    versions = (1, 2) if args.version == "both" else (int(args.version),)
    if args.matrix:
        print(json.dumps({"include": [
            dict(instance=case.instance, trucks=case.trucks, drones=case.drones, version=version)
            for case in cases for version in versions
        ]}, separators=(",", ":")))
        return
    long_limit = min(LONG_LIMIT_SECONDS, args.time_limit_cap or LONG_LIMIT_SECONDS)
    if 1 in versions:
        warm = sum(case.workbook_routes is not None for case in cases)
        print(f"V1: {warm} workbook starts x {min(WARM_LIMIT_SECONDS, long_limit)} s, "
              f"{len(cases) - warm} cold starts x {long_limit} s")
    if 2 in versions:
        print(f"V2: {len(cases)} v4 initial solutions x {long_limit} s")
    print(f"Parallelism: up to {min(5, len(cases) * len(versions))} cases, 1 CPLEX thread per case")
    if args.plan:
        return

    from docplex.mp.model import Model

    with Model(name="runtime_check") as model:
        if not model.environment.has_cplex:
            parser.error("Run with a Python environment that has the CPLEX Python API and DOcplex")
    output = (args.out_dir or HERE / "result" / datetime.now().strftime("vi_%Y%m%d_%H%M%S")).resolve()
    output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(CONFIG, output / CONFIG.name)
    with tempfile.TemporaryDirectory(prefix="milp-v4-build-") as temp:
        initializer = Path(temp) / ("export_v4_initial.exe" if sys.platform == "win32" else "export_v4_initial")
        if 2 in versions:
            subprocess.run(
                [args.compiler, "-std=c++17", "-O2", "-I", str(args.v4_source.resolve()),
                 str(HERE / "export_v4_initial.cpp"), "-o", str(initializer)],
                check=True,
            )
        results = []
        if args.memory_limit_mib is None:
            run_case = _run_case
            executor = ProcessPoolExecutor(max_workers=5, mp_context=multiprocessing.get_context("spawn"))
        else:
            run_case = partial(_run_case_with_memory_limit, memory_limit_mib=args.memory_limit_mib)
            executor = ThreadPoolExecutor(max_workers=5)
        with executor as pool:
            futures = {
                pool.submit(run_case, case, version, output, initializer, args.time_limit_cap): (case, version)
                for case in cases for version in versions
            }
            for future in as_completed(futures):
                try:
                    record = future.result()
                except Exception as error:
                    case, version = futures[future]
                    record = task_record(case, version, args.time_limit_cap)
                    record["error"] = f"{type(error).__name__}: {error}"
                    record["result"] = f"{_case_stem(case, version)}.json"
                    _recover_solution(record, output / record["result"])
                    _write_json(output / record["result"], record)
                results.append(record)
                _write_summary(output, results)
                print(f"[{len(results)}/{len(futures)}] {record['result']}: {record['status']}", flush=True)
    print(f"Summary: {output / 'summary.csv'}")
    return int(any(row["status"] == "error" or "Error:" in row["status"] for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
