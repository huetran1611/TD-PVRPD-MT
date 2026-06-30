import time
from pathlib import Path

def solve(config_path, instance_path, **kwargs):
    time.sleep(0.05)
    return {
        'status': 'OPTIMAL (stub)',
        'objective_Cmax': 123.45,
        'total_wait_time': 0.0,
        'routes_tech': [],
        'routes_drone': [],
        'waiting_times': {},
        'energies': [],
        'solution_available': True,
        'selected_arc_counts': {'technician': 0, 'drone': 0},
        'extraction_warnings': [],
        'model_stats': {},
        'solve_details': {'status':'stub','time':0.01},
        'memory_start_mb': {},
        'memory_end_mb': {},
        'precompute_time_sec':0.0,
        'solve_time_sec':0.01,
        'instance': str(instance_path),
    }
