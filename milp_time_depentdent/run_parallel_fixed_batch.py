import argparse
import csv
import json
import os
import re
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, Iterable, List


CPLEX_STUDIO_PY39 = r"C:\Program Files\IBM\ILOG\CPLEX_Studio221\cplex\python\3.9\x64_win64"
CPLEX_STUDIO_BIN = r"C:\Program Files\IBM\ILOG\CPLEX_Studio221\cplex\bin\x64_win64"


def _parse_customer_counts(raw: str) -> List[int]:
    if not raw:
        return []
    values = []
    for part in re.split(r"[,\s;]+", raw.strip()):
        if part:
            values.append(int(part))
    return values


def _is_base_instance(path: Path) -> bool:
    return (
        path.suffix == ".txt"
        and not path.name.endswith(".theta_ijl.txt")
        and not path.name.endswith(".vmax_ij.txt")
    )


def _select_instances(instances_dir: Path, pattern: str, customer_counts: List[int]) -> List[Path]:
    if customer_counts:
        instances = []
        for count in customer_counts:
            instances.extend(instances_dir.glob(f"{count}.*.txt"))
    else:
        instances = list(instances_dir.glob(pattern))
    return sorted(p for p in instances if _is_base_instance(p))


def _override_count_line(line: str, key: str, value: int) -> str:
    if line.lower().startswith(key):
        return f"{key} {value}"
    return line


def _prepare_instance_variant(instance: Path, out_dir: Path, truck_count: int, drone_count: int) -> Path:
    # If no overrides requested, keep original instance.
    if truck_count is None and drone_count is None:
        return instance

    # If the instance already appears to be a variant (contains truck/drone labels
    # in the filename like '<name>.truck2.drone2'), don't create another variant
    # (useful when running over result/.../instance_variants).
    if re.search(r"\.truck\d+\.drone\d+$", instance.stem):
        return instance

    variants_dir = out_dir / "instance_variants"
    variants_dir.mkdir(parents=True, exist_ok=True)

    truck_label = str(truck_count) if truck_count is not None else "orig"
    drone_label = str(drone_count) if drone_count is not None else "orig"
    variant = variants_dir / f"{instance.stem}.truck{truck_label}.drone{drone_label}.txt"

    lines = instance.read_text(encoding="utf-8").splitlines()
    new_lines = []
    for line in lines:
        if truck_count is not None:
            line = _override_count_line(line, "trucks_count", truck_count)
        if drone_count is not None:
            line = _override_count_line(line, "drones_count", drone_count)
        new_lines.append(line)
    variant.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    for suffix in (".vmax_ij.txt", ".theta_ijl.txt"):
        src = instance.with_name(instance.stem + suffix)
        dst = variant.with_name(variant.stem + suffix)
        if src.exists():
            shutil.copyfile(src, dst)
    return variant


def _ensure_paths() -> None:
    script_dir = Path(__file__).resolve().parent
    if str(script_dir) not in sys.path:
        sys.path.insert(0, str(script_dir))
    if CPLEX_STUDIO_PY39 not in sys.path:
        sys.path.insert(0, CPLEX_STUDIO_PY39)
    os.environ["PATH"] = CPLEX_STUDIO_BIN + os.pathsep + os.environ.get("PATH", "")


def _format_route(route: Dict[str, Any]) -> str:
    who = "Tech" if "tech" in route else "Drone"
    idx = route.get("tech", route.get("drone"))
    arcs = " -> ".join(str(b) for _, b in route.get("arcs", []))
    if arcs and not arcs.startswith("0"):
        arcs = "0 -> " + arcs
    extra = []
    if route.get("trip_time") is not None:
        extra.append(f"Trip t={route['trip_time']:.2f}s")
    if route.get("start_time") is not None:
        extra.append(f"Start={route['start_time']:.2f}s")
    if route.get("return_time") is not None:
        extra.append(f"End={route['return_time']:.2f}s")
    if route.get("return_energy") is not None:
        extra.append(f"Eret={route['return_energy']:.2f}/{route.get('energy_cap', '?')}")
    suffix = f"  [{', '.join(extra)}]" if extra else ""
    return f"{who} {idx}, Trip {route.get('trip')}: {arcs}{suffix}"


def _format_text_report(res: Dict[str, Any]) -> str:
    lines = [
        "==================== RESULT ====================",
        f"Instance: {res.get('instance')}",
        f"Status  : {res.get('status')}",
    ]
    if res.get("objective_Cmax") is not None:
        lines.append(f"Cmax    : {res['objective_Cmax']:.4f} s")
    if res.get("total_wait_time") is not None:
        lines.append(f"Sum(Wi) : {res['total_wait_time']:.4f} s")
    lines.append(f"Model   : {res.get('model_stats', {})}")
    lines.append(f"Solution object: {res.get('solution_available')}")
    lines.append(f"Selected arcs  : {res.get('selected_arc_counts')}")
    if res.get("solve_details"):
        lines.append(f"Solve details  : {res['solve_details']}")
    if res.get("extraction_warnings"):
        lines.append("\n-- Extraction Warnings --")
        lines.extend("  " + warning for warning in res["extraction_warnings"])

    if res.get("routes_tech"):
        lines.append("\n-- Technician Routes --")
        lines.extend("  " + _format_route(rt) for rt in res["routes_tech"])
    else:
        lines.append("\n-- Technician Routes --")
        lines.append("  No technician route extracted.")
    if res.get("routes_drone"):
        lines.append("\n-- Drone Routes --")
        lines.extend("  " + _format_route(rd) for rd in res["routes_drone"])
    else:
        lines.append("\n-- Drone Routes --")
        lines.append("  No drone route extracted.")
    if res.get("waiting_times"):
        lines.append("\n-- Waiting Times (per customer) --")
        for i in sorted(res["waiting_times"], key=lambda x: int(x)):
            lines.append(f"  Customer {i}: {res['waiting_times'][i]:.2f}")
    if res.get("energies"):
        lines.append("\n-- Drone Trip Energies --")
        for e in res["energies"]:
            lines.append(f"  Drone {e['drone']}, Trip {e['trip']}: {e['energy']:.2f} / {e['cap']}")

    lines.append(f"\nPrecompute time: {res.get('precompute_time_sec')} s")
    lines.append(f"Total solve time: {res.get('solve_time_sec')} s")
    lines.append(f"Memory start: {res.get('memory_start_mb')}")
    lines.append(f"Memory end  : {res.get('memory_end_mb')}")
    return "\n".join(lines) + "\n"


def _solve_one(task: Dict[str, Any]) -> Dict[str, Any]:
    _ensure_paths()
    from mssvtde_solver_edge_time import solve

    instance = Path(task["instance"])
    out_dir = Path(task["out_dir"])
    config = task["config"]
    time_limit = int(task["time_limit"])
    run_tag = task["run_tag"]
    output_stem = task.get("output_stem", instance.stem)
    cplex_workdir = Path(task["cplex_workdir"]) / output_stem
    started = time.time()

    try:
        res = solve(
            config,
            str(instance),
            time_limit=time_limit,
            cplex_threads=int(task["cplex_threads"]),
            cplex_workmem_mb=float(task["cplex_workmem_mb"]),
            cplex_treememory_mb=float(task["cplex_treememory_mb"]),
            cplex_nodefile=int(task["cplex_nodefile"]),
            cplex_workdir=str(cplex_workdir),
            cplex_memory_emphasis=bool(task["cplex_memory_emphasis"]),
            verbose=False,
        )
    except Exception as exc:
        res = {
            "status": f"Unexpected Error: {exc}",
            "objective_Cmax": None,
            "total_wait_time": None,
            "routes_tech": [],
            "routes_drone": [],
            "waiting_times": {},
            "energies": [],
            "solution_available": False,
            "selected_arc_counts": {"technician": 0, "drone": 0},
            "extraction_warnings": [],
            "model_stats": {},
            "solve_details": {},
            "memory_start_mb": {},
            "memory_end_mb": {},
            "precompute_time_sec": None,
            "solve_time_sec": round(time.time() - started, 3),
            "instance": str(instance),
        }

    json_path = out_dir / f"{output_stem}_td_{task['run_label']}_{run_tag}.json"
    txt_path = out_dir / f"{output_stem}_td_{task['run_label']}_{run_tag}.txt"
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with txt_path.open("w", encoding="utf-8") as f:
        f.write(_format_text_report(res))

    ms = res.get("model_stats") or {}
    details = res.get("solve_details") or {}
    mem_end = res.get("memory_end_mb") or {}
    selected = res.get("selected_arc_counts") or {}
    return {
        "instance": task.get("source_instance", instance.name),
        "solved_instance": instance.name,
        "truck_count_arg": task.get("truck_count"),
        "drone_count_arg": task.get("drone_count"),
        "status": res.get("status"),
        "Cmax": res.get("objective_Cmax"),
        "SumWi": res.get("total_wait_time"),
        "solution_available": res.get("solution_available"),
        "selected_tech_arcs": selected.get("technician"),
        "selected_drone_arcs": selected.get("drone"),
        "mip_gap": details.get("mip_relative_gap"),
        "best_bound": details.get("best_bound"),
        "nodes": details.get("nb_nodes_processed"),
        "iterations": details.get("nb_iterations"),
        "constraints": ms.get("constraints"),
        "variables": ms.get("variables"),
        "binary": ms.get("binary"),
        "continuous": ms.get("continuous"),
        "rss_mb": mem_end.get("rss_mb"),
        "peak_rss_mb": mem_end.get("peak_rss_mb"),
        "private_mb": mem_end.get("private_mb"),
        "precompute_s": res.get("precompute_time_sec"),
        "solve_s": res.get("solve_time_sec"),
        "json": str(json_path),
        "txt": str(txt_path),
    }


def _write_summary(path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    rows = list(rows)
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--instances-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--time-limit", type=int, default=36000)
    parser.add_argument("--pattern", default="*.txt")
    parser.add_argument(
        "--customer-counts",
        default="",
        help="Optional customer counts, for example '10,20,50'. If set, runs n.*.txt for each count.",
    )
    parser.add_argument("--truck-count", type=int, default=None, help="Optional override for trucks_count in each instance.")
    parser.add_argument(
        "--drone-count",
        dest="drone_count",
        type=int,
        default=None,
        help="Optional override for drones_count in each instance.",
    )
    parser.add_argument("--cplex-threads", type=int, default=1)
    parser.add_argument("--cplex-workmem-mb", type=float, default=1024.0)
    parser.add_argument("--cplex-treememory-mb", type=float, default=4096.0)
    parser.add_argument("--cplex-nodefile", type=int, default=3)
    parser.add_argument("--cplex-memory-emphasis", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cplex_workdir = out_dir / "cplex_work"
    cplex_workdir.mkdir(parents=True, exist_ok=True)
    run_tag = time.strftime("%Y%m%d_%H%M%S")
    customer_counts = _parse_customer_counts(args.customer_counts)
    instances_dir = Path(args.instances_dir)
    instances = _select_instances(instances_dir, args.pattern, customer_counts)
    if not instances:
        if customer_counts:
            raise FileNotFoundError(f"No instances matched customer counts {customer_counts} in {args.instances_dir}")
        raise FileNotFoundError(f"No instances matched {args.pattern} in {args.instances_dir}")

    truck_label = str(args.truck_count) if args.truck_count is not None else "instance"
    drone_label = str(args.drone_count) if args.drone_count is not None else "instance"
    run_label = f"{truck_label}truck_{drone_label}drone"
    summary_path = out_dir / f"summary_{run_label}_{run_tag}.csv"
    config_copy = out_dir / f"config_used_{run_label}_{run_tag}.json"
    with open(args.config, "r", encoding="utf-8") as src, config_copy.open("w", encoding="utf-8") as dst:
        dst.write(src.read())

    print(f"Config: {config_copy}")
    print(f"Summary: {summary_path}")
    print(f"Instances: {len(instances)} | workers={args.workers} | time_limit={args.time_limit}s")
    if customer_counts:
        print(f"Customer counts: {customer_counts}")
    else:
        print(f"Pattern: {args.pattern}")
    print(f"Truck count override: {args.truck_count if args.truck_count is not None else 'use instance file'}")
    print(f"Drone count override: {args.drone_count if args.drone_count is not None else 'use instance file'}")
    print(
        "CPLEX params: "
        f"threads={args.cplex_threads}, "
        f"workmem={args.cplex_workmem_mb} MB, "
        f"treememory={args.cplex_treememory_mb} MB, "
        f"nodefile={args.cplex_nodefile}, "
        f"memory_emphasis={args.cplex_memory_emphasis}, "
        f"workdir={cplex_workdir}"
    )

    rows: List[Dict[str, Any]] = []
    prepared_instances = [
        _prepare_instance_variant(instance, out_dir, args.truck_count, args.drone_count)
        for instance in instances
    ]
    tasks = [
        {
            "instance": str(prepared_instance),
            "source_instance": source_instance.name,
            "output_stem": source_instance.stem,
            "config": str(config_copy),
            "out_dir": str(out_dir),
            "time_limit": args.time_limit,
            "run_tag": run_tag,
            "run_label": run_label,
            "truck_count": args.truck_count,
            "drone_count": args.drone_count,
            "cplex_threads": args.cplex_threads,
            "cplex_workmem_mb": args.cplex_workmem_mb,
            "cplex_treememory_mb": args.cplex_treememory_mb,
            "cplex_nodefile": args.cplex_nodefile,
            "cplex_workdir": str(cplex_workdir),
            "cplex_memory_emphasis": args.cplex_memory_emphasis,
        }
        for source_instance, prepared_instance in zip(instances, prepared_instances)
    ]

    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(_solve_one, task) for task in tasks]
        for idx, future in enumerate(as_completed(futures), 1):
            row = future.result()
            rows.append(row)
            _write_summary(summary_path, rows)
            print(f"[{idx}/{len(tasks)}] {row['instance']} -> {row['status']} | Cmax={row['Cmax']}")

    _write_summary(summary_path, rows)
    print("Done.")


if __name__ == "__main__":
    main()
