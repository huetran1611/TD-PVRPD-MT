import math
from docplex.mp.constants import EffortLevel, WriteLevel

def vi1(m,data,case):
    service=min([*data['sigma_tech'].values(), *data['sigma_drone'].values()])
    bound=math.ceil(case['size']/(case['trucks']+case['drones']))*service
    m.add_constraint(data['Cmax_var']>=bound,ctname='VI1')
    return bound

def v4_start(m,data,case):
    start=m.new_solution()
    for kind,arcs,used,visits in [('T','X_vars','Utech_trip','Vtech_in'),('D','Y_vars','Udrone_trip','Vdrone_in')]:
        for k in range(case['trucks'] if kind=='T' else case['drones']):
            for r,nodes in enumerate(case['routes'][kind+str(k)],1):
                start.add_var_value(data[used][k,r],1)
                for i,j in zip(nodes,nodes[1:]):
                    start.add_var_value(data[visits][j,k,r],1)
                    start.add_var_value(data[arcs][i,j,k,r],1)
    m.add_mip_start(start,write_level=WriteLevel.DiscreteVars,complete_vars=True,effort_level=EffortLevel.SolveMIP)

def vi2_vi3(m,data,case):
    c=data['Cmax_var']
    speeds={ij:v*max(data['theta_ij_l_map'][ij].values()) for ij,v in data['V_ij_base_map'].items()}
    for k in range(case['trucks']):
        m.add_constraint(c>=m.sum(x*(data['d_matrix'][i,j]/speeds[i,j]+data['sigma_tech'].get(j,0))
                                  for (i,j,v,r),x in data['X_vars'].items() if v==k),ctname=f'VI2_{k}')
    for k in range(case['drones']):
        m.add_constraint(c>=m.sum(y*(data['T_drone'][i,j]+data['sigma_drone'].get(j,0))
                                  for (i,j,v,r),y in data['Y_vars'].items() if v==k),ctname=f'VI3_{k}')

def v1(m,data,case):
    return vi1(m,data,case)

def v2(m,data,case):
    bound=vi1(m,data,case)
    v4_start(m,data,case)
    return bound

def v3(m,data,case):
    bound=vi1(m,data,case)
    vi2_vi3(m,data,case)
    v4_start(m,data,case)
    return bound
