"""LaTeX row fragments compatible with the current paper's Tables 3–7; no paper edit."""
import argparse,csv,json,math
from pathlib import Path
from paper_data import DS,METHODS
NAMES=dict(zip(METHODS,['CORDS','StatAdvisor','Joint-Greedy','Nominal','Local-Min','Global-Min','Global-Max','Local-Max']))
def run(evidence,data,out):
 s=json.loads((evidence/'summary.json').read_text());rq={a['id']:a for a in s['rq1']};macros={}
 def csvrows(name):return list(csv.DictReader((data/name).open()))
 rep=csvrows('table3-replay.csv');macros['rowsReplay']=[r['dataset'].capitalize()+' & '+' & '.join(f"{int(r[k]):,}" for k in ('sets','Main','Extra','Matches')) for r in rep];macros['rowsReplay'].append('\\midrule Total & '+' & '.join(f"{sum(int(r[k]) for r in rep):,}" for k in ('sets','Main','Extra','Matches')))
 def arm(n,method,b):return rq[f'{n}|joint_greedy|B{b}|train-min'] if method=='reorder' else rq[f'{n}|{method}|B{b}']
 accuracy=[]
 for method,label in [('noext','NoExt'),('all','All')]:
  cells=[label,'0' if method=='noext' else '--']
  for n in DS:
   r=rq[f'{n}|{method}'];cells.extend([str(r['actual_count']),f"{r['MALE']:.5f}",f"{r['Q95']:.2f}",f"{r['Q99']:.2f}"])
  accuracy.append(' & '.join(cells))
 for method in ['cords','statadvisor','nominal','joint_greedy','reorder','local_min','global_min','local_max','global_max']:
  for b in (5,8):
   cells=[('Reorder' if method=='reorder' else NAMES[method]) if b==5 else '',str(b)]
   for n in DS:
    r=arm(n,method,b);best=min(arm(n,x,b)['MALE'] for x in METHODS+['reorder']);v=f"{r['MALE']:.5f}";v='\\textbf{'+v+'}' if r['MALE']==best else v
    cells.extend([str(r['actual_count']),v,f"{r['Q95']:.2f}",f"{r['Q99']:.2f}"])
   accuracy.append(' & '.join(cells))
 macros['rowsAccuracy']=accuracy
 risk={(r['method'],int(r['budget'])):r for r in csvrows('table5-six-risks.csv')};keys=('F_min','minimum_sum','Z_canonical','uniform_mean_sum','maximum_sum','F_max')
 macros['rowsRisk']=[NAMES[method]+' & '+' & '.join(f'{float(risk[method,b][key]):.5f}' for b in (5,8) for key in keys) for method in METHODS]
 struct={(r['dataset'],r['method']):r for r in csvrows('table6-b8-structure.csv')}
 macros['rowsStructure']=[NAMES[method]+' & '+' & '.join((f'{float(struct[n,method][key]):.4f}' if key=='span_MALE' else struct[n,method][key]) for n in DS for key in ('k','conflicts','orientations','span_MALE')) for method in METHODS]
 macros['rowsComparisons']=[r['priority'].replace('shared_worst','Worst').capitalize()+' & '+' & '.join(f'{float(r[key]):.5f}' for key in ('Nominal','Global_Max','Local_Max'))+' & '+' & '.join(f'{100*float(r[key]):+.2f}' for key in ('reduction_vs_Nominal','reduction_vs_Local_Max')) for r in csvrows('table7-order-contrast.csv')]
 text='% New S4 data; frozen before historical comparison. Tables 3–7 only.\n'
 for name,lines in macros.items():text+='\\newcommand{\\'+name+'}{%\n'+'\n'.join(line+' \\\\' for line in lines)+'\n}\n\n'
 out.write_text(text)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--evidence',type=Path,required=True);p.add_argument('--data',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.evidence,a.data,a.out)
