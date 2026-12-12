"""Resume only unfinished MILP jobs. Run in a Python environment with full CPLEX."""
import argparse, csv, hashlib, json, math, os, subprocess, sys, zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
out=Path('results')
def restore():
    snapshot=Path('snapshot.zip')
    if hashlib.sha256(snapshot.read_bytes()).hexdigest()!=Path('snapshot.sha256').read_text().strip():
        raise ValueError('snapshot.zip checksum failed')
    with zipfile.ZipFile(snapshot) as archive:
        for entry in archive.namelist():
            path=Path(entry)
            if path.is_absolute() or '..' in path.parts:
                raise ValueError(entry)
            if not path.exists():
                archive.extract(entry)
            elif path.read_bytes()!=archive.read(entry):
                raise ValueError(f'File differs from original snapshot: {entry}')
    starts=json.loads(Path('starts.json').read_text())
    if len(starts)!=72: raise ValueError('Expected 72 starts')
    return [(key,v) for key in starts for v in ('v1','v2','v3')]

def completed(path):
    r=json.loads(path.read_text())
    if not math.isfinite(r['native_lb']) or r['native_lb']<r['service_bound_s']-1e-4:
        raise ValueError(f'Invalid bound: {path}')
    if r['solve_details']['time']<599 and 'optimal' not in r['native_status'].lower():
        raise ValueError(f'Unexpected early stop: {path}')
    return r

def summary(jobs):
    pending=[]
    with open('runs.csv.tmp','w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['Instance','Trucks','Drones','Version','LB_s','UB_s','Gap_fraction','CPLEX_s','Status','Start_s','Source'])
        for key,v in jobs:
            p=out/f'{key}-{v}.json'
            if not p.exists():
                pending.append((key,v))
                continue
            r=completed(p)
            w.writerow([r['instance'],r['trucks'],r['drones'],v,r['native_lb'],r['objective_Cmax'],r['solve_details']['mip_relative_gap'],r['solve_details']['time'],r['native_status'],r['start_s'],p.name])
    Path('runs.csv.tmp').replace('runs.csv')
    Path('pending.txt').write_text(''.join(f'{key}-{v}\n' for key,v in pending))
    print(f'{len(jobs)-len(pending)}/{len(jobs)} complete, {len(pending)} pending',flush=True)
    return pending

def check_solver():
    import cplex, docplex
    from docplex.mp.model import Model
    print('CPLEX',cplex.__version__,'DOcplex',docplex.__version__,flush=True)
    with Model('size_check') as m:
        m.parameters.threads=1
        x=m.binary_var_list(1001)
        m.minimize(m.sum(x))
        m.add_constraint(m.sum(x)>=1)
        if m.solve() is None or abs(m.objective_value-1)>1e-6:
            raise RuntimeError('Full CPLEX runtime required')

def solve(job):
    key,v=job
    p=out/f'{key}-{v}.json'
    if p.exists():return
    with p.with_suffix('.log').open('w',encoding='utf-8') as f:
        subprocess.run([sys.executable,'-u','experiment.py',key,v],stdout=f,stderr=subprocess.STDOUT,check=True)
    r=completed(p)
    print(p.stem,'LB',round(r['native_lb'],4),r['native_status'],flush=True)

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--status',action='store_true',help='Extract and count only, no CPLEX needed')
    cli.add_argument('--check',action='store_true',help='Test full CPLEX and exit')
    cli.add_argument('--workers',type=int,choices=range(1,6),default=5)
    args=cli.parse_args()
    jobs=restore()
    pending=summary(jobs)
    if args.status or not pending:sys.exit(0)
    os.environ['PYTHONUTF8']='1'
    check_solver()
    if args.check:sys.exit(0)
    errors=[]
    with ThreadPoolExecutor(args.workers) as pool:
        tasks={pool.submit(solve,j):j for j in pending}
        for future in as_completed(tasks):
            if future.exception():
                errors.append(tasks[future])
                print(tasks[future],future.exception(),flush=True)
    if summary(jobs) or errors:sys.exit(1)
