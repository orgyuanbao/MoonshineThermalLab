"""Run the fixed, additional batch defined in peak_protocol.json.

Default mode independently computes all solutions and compares them to the
distributed files. --output writes into an empty folder.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from peak_study import evaluate, compare, csv_rows
from grid_study import (BASE, TAU, SLACK, PROTOCOL, check_inputs, kernel, np,
                        WeakResponses, Certificates, maximum_abs, reduced_prediction, summarize)
from verify_math import require

def run():
    spec=(BASE/'peak_protocol.json').read_bytes()
    extra=json.loads(spec)
    require((extra['rank'],extra['threshold'],extra['n']) ==
            (PROTOCOL['rank'],TAU,PROTOCOL['n']), "Different comparison conditions")
    data=check_inputs()
    def sample(seed,count):
        return np.exp(np.random.default_rng(seed).uniform(np.log(.2),np.log(5.),(count,4)))
    H=sample(extra['seed'],extra['count'])
    earlier=np.vstack([data[name] for name in ('train','tune','original','holdout')]+[sample(20261121,128)])
    require(len(set(map(tuple,H)))==extra['count'] and
            not (set(map(tuple,H)) & set(map(tuple,earlier))), 'Unexpected overlap')
    summary=dict(protocol_sha256=hashlib.sha256(spec).hexdigest())
    rows=[]
    for n in extra['n']:
        g=kernel.Geometry(n)
        V=data[f'V{n}']
        model=kernel.Reduced(g,V)
        cache=WeakResponses(g,V)
        blocks=Certificates(g)
        for index,h in enumerate(H):
            pred,coeff=reduced_prediction(model,h)
            vals,v=evaluate(cache,pred,coeff,h)
            residual=g.b-g.action(h,pred)
            vals['two_endpoint']=blocks.bound('two_endpoint',residual)
            decisions={name:int(vals[name]>TAU) for name in extra['fixed']}
            require(maximum_abs(v-cache.lu.solve(residual))<SLACK,'Cache mismatch')
            # Truth is read only after all four decisions.
            err=maximum_abs(kernel.full_solve(g,h)[0]-pred)
            require(min(vals[k] for k in extra['fixed'])+SLACK>=err,'Upper bound violated')
            rows.append(dict(stream=extra['stream'],n=n,index=index,left=h[0],right=h[1],
                       bottom=h[2],top=h[3],**vals,**{'alarm_'+k:v for k,v in decisions.items()},error=err))
    for n in (*extra['n'],None):
        block=[r for r in rows if n is None or r['n']==n]
        stats={k:summarize(block,k,'error') for k in extra['fixed']}
        summary[str(n or 'all')]=stats
        print(n or 'all',len(block),'actual',stats['two_peak']['exceedances'],
              'alarms',[x['alarms'] for x in stats.values()],
              'false',[x['false_alarms'] for x in stats.values()],
              'missed',[x['missed'] for x in stats.values()])
    return summary,rows


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,help='empty folder for new results')
    dest=parser.parse_args().output
    if dest is not None:
        dest.mkdir(parents=True,exist_ok=True)
        if any(dest.iterdir()):
            raise SystemExit('Choose a new or empty directory')
    summary,rows=run()
    if dest is None:
        compare(summary,json.loads((BASE/'results'/'peak_extra.json').read_text(encoding='utf8')),'summary')
        old=csv_rows(BASE/'results'/'peak_extra.csv')
        for idx,(new,ref) in enumerate(zip(rows,old,strict=True)):
            compare(new,ref,f'row {idx}')
        print('Verified',len(rows),'new frozen-prediction comparisons.')
    else:
        (dest/'peak_extra.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf8')
        with (dest/'peak_extra.csv').open('x',newline='',encoding='utf8') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
