import json, math, re, sys, tempfile
from pathlib import Path
from solver import solve
from variants import v1,v2,v3

key,version=sys.argv[1:]
case=json.loads(Path('starts.json').read_text())[key]
name=case['instance']
fleet=str(case['trucks'])
info=dict(instance=name,trucks=int(fleet),drones=int(fleet),version=version,start_s=case['start_s'] if version!='v1' else None)
models=[]
def prepare(m,data):
    assert data['num_technicians']==data['num_drones']==int(fleet)
    assert data['time_intervals_T'][1]==3600 and data['num_customers']==case['size']
    info['service_bound_s']={'v1':v1,'v2':v2,'v3':v3}[version](m,data,case)
    info['horizon_s']=data['tech_horizon_end']
    m.parameters.mip.strategy.probe.set(-1)
    m.parameters.mip.display.set(3)
    m.parameters.randomseed.set(42)
    m.parameters.timelimit.set(600)
    models.append(m)
    print(info,flush=True)

with tempfile.TemporaryDirectory() as tmp:
    for suffix in ('.txt','.theta_ijl.txt','.vmax_ij.txt'):
        raw=(Path('input')/(name+suffix)).read_text()
        if suffix=='.txt':
            raw=re.sub(r'(?m)^(trucks_count|drones_count) +[0-9]+',lambda m:m[1]+' '+fleet,raw)
        (Path(tmp)/(name+suffix)).write_text(raw)
    result=solve('config.json',str(Path(tmp)/(name+'.txt')),time_limit=600,cplex_threads=1,
                 cplex_workmem_mb=512,verbose=True,prepare=prepare)
    native=models[0].get_cplex().solution
    result['native_lb']=native.MIP.get_best_objective()
    result['native_status']=native.get_status_string()
    result['native_nodes']=native.progress.get_num_nodes_processed()
result.update(info)
for field,value in result['solve_details'].items():
    if isinstance(value,float) and not math.isfinite(value):
        result['solve_details'][field]=None
target=Path('results')/f'{key}-{version}.json'
target.with_suffix('.tmp').write_text(json.dumps(result,indent=2,allow_nan=False))
target.with_suffix('.tmp').replace(target)
print(result['status'],result['objective_Cmax'],result['solve_details'],result['native_lb'])
