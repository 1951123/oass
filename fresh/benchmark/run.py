"""S5 offline fresh-process loading and serial A/B timing; no database dependencies."""
import argparse,gzip,json,math,os,platform,resource,subprocess,sys,time
from pathlib import Path
import numpy as np
from common import sha,write
from data import Data
from graphs import iter_maximal_matchings
import selection
from oracle import (build_group_tables,exact_dfs_extreme,full_permutation_extreme,
                    run_global_greedy_ablation,score_order)
DATASETS=('census13','forest10','dmv11','power7')
METHODS=('nominal','joint_greedy','reorder','local_min','global_min','global_max','local_max')
ALGORITHMS=('full_permutation','orientation_dfs','group_bound')
THREADS=('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS')

def environment():
 assert all(os.environ.get(k)=='1' for k in THREADS)
 return {'python':platform.python_version(),'numpy':np.__version__,'system':platform.platform(),
  'cpu':subprocess.check_output(['lscpu'],text=True),'memory':Path('/proc/meminfo').read_text(),
  'thread_environment':{k:os.environ[k] for k in THREADS},
  'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
  'source_files':{p.name:sha(p) for p in sorted(Path(__file__).parent.glob('*.py'))}}

def load(s2,name,frozen):
 d=Data(s2,name)
 with gzip.open(frozen/(name+'.json.gz'),'rt') as f:r=json.load(f)
 got=dict(d.provenance);got.pop('load_seconds')
 assert got==r['input']['s2'],'S2 input differs from S3 primary'
 assert 'diagnostic_only_relation_override' not in got
 return d,r

def reorder(d,ids):
 chosen=tuple(d.index[c] for c in sorted(ids));t=time.perf_counter()
 groups,conflicts=build_group_tables(d,chosen);table=time.perf_counter()-t;t=time.perf_counter()
 r=exact_dfs_extreme(d,chosen,groups,conflicts,'min',False)
 r.update(table_seconds=table,search_seconds=time.perf_counter()-t)
 r['seconds']=r['table_seconds']+r['search_seconds'];return r

def verify_a(d,r,method,reference):
 source='joint_greedy' if method=='reorder' else method
 ref=reference['diagnostics'][source]['rounds'];actual=r['result']['rounds'];assert len(ref)==len(actual)
 for x,y in zip(actual,ref):
  assert x['depth']==y['depth'] and x['winner_id']==y['winner_id'] and x['stop_reason']==y['stop_reason']
  assert x['candidate_scores']==y['candidate_scores'],(d.dataset,method,x['depth'],'candidate mismatch')
 want=reference['metrics']['by_arm'][source]['8'];sel=r['result']['budgets'][8]
 assert sel['ids']==want['selected_ids'] and sel['insertion_order']==want['insertion_order']
 expected=want['deployed_order_ids']
 if method=='reorder':
  expected=next(x['deployment_order_ids'] for x in reference['joint_diagnostic_arms'] if x['budget']==8 and x['priority_rule']=='train-min')
 assert r['deployment_order']==expected
 assert r['result']['final_stop_reason']==reference['diagnostics'][source]['final_stop_reason']
 return {'status':'PASS','candidate_scores':sum(len(x['candidate_scores']) for x in ref),'rounds':len(ref)}

def stage_a(d,ref,out):
 out.mkdir(parents=True,exist_ok=True)
 for repeat in range(1,4):
  ordered=METHODS[repeat-1:]+METHODS[:repeat-1];joint=None
  for method in ordered:
   target=out/f'{d.dataset}-{method}-{repeat}.json';assert not target.exists()
   if method in ('joint_greedy','reorder') and joint is not None:
    result,seconds,cpu=joint
   else:
    t=time.perf_counter();c=time.process_time()
    result=selection.joint_greedy(d) if method in ('joint_greedy','reorder') else selection.run_objective_method(d,method)
    seconds=time.perf_counter()-t;cpu=time.process_time()-c
    if method in ('joint_greedy','reorder'):joint=(result,seconds,cpu)
   ids=result['budgets'][8]['ids'];extra=None;extra_cpu=0
   if method in ('reorder','local_min'):
    t=time.process_time();extra=reorder(d,ids);extra_cpu=time.process_time()-t
   deployment=extra['witness_ids'] if extra else result['budgets'][8]['insertion_order'] if method=='joint_greedy' else sorted(ids)
   if method=='global_min':deployment=result['final_shared_witnesses']['minimum_order_ids']
   row={'dataset':d.dataset,'method':method,'repeat':repeat,'rotation':list(ordered),
    'selection_seconds':seconds,'delivery_extra':extra,'delivery_seconds':seconds+(extra['seconds'] if extra else 0),
    'cpu_seconds':cpu+extra_cpu,'process_peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    'shared_joint_prefix':method in ('joint_greedy','reorder'),'deployment_order':deployment,'result':result}
   row['verification']=verify_a(d,row,method,ref);write(target,row)
   print('A',d.dataset,method,repeat,round(row['delivery_seconds'],3),flush=True)

def verify_b(d,result,ref):
 expected=ref['diagnostics'][result['direction']]['rounds'];assert len(result['rounds'])==len(expected)
 selected=[]
 for a,b in zip(result['rounds'],expected):
  assert a['winner_id']==b['winner_id'] and a['stop_reason']==b['stop_reason']
  assert [(x['candidate_id'],x['objective_sum']) for x in a['candidate_scores']]==[(x['candidate_id'],x['objective_sum']) for x in b['candidate_scores']]
  for x in a['candidate_scores']:x['selected_ids']=sorted(selected+[x['candidate_id']])
  if a['winner_id']:selected.append(a['winner_id'])
 want=ref['metrics']['by_arm'][result['direction']]['8']
 assert result['selected_ids']==want['selected_ids'] and result['insertion_order_ids']==want['insertion_order']
 result['verification']={'status':'PASS','candidate_scores':result['candidate_score_count'],'against':'fresh S3 primary'}

def stage_b_schedule(repeat, directions=('global_min','global_max')):
 rotation=repeat-1
 return [(direction,algo) for direction in directions for algo in ALGORITHMS[rotation:]+ALGORITHMS[:rotation]]

def stage_b(d,ref,out,directions=('global_min','global_max'),fixed_diagnostics=True):
 out.mkdir(parents=True,exist_ok=True)
 for repeat in range(1,4):
  jobs=stage_b_schedule(repeat,directions)
  for direction,algo in jobs:
   p=out/f'{d.dataset}-{direction}-{algo}-{repeat}.json';assert not p.exists();cpu=time.process_time()
   r=run_global_greedy_ablation(d,direction,algo,repeat)
   r['schedule']=[list(j) for j in jobs]
   r['cpu_seconds']=time.process_time()-cpu;r['process_peak_rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
   verify_b(d,r,ref);write(p,r);print('B',d.dataset,direction,algo,repeat,round(r['selection_seconds'],3),flush=True)
 if not fixed_diagnostics:return
 # Fixed-set diagnostics are separate from complete outer-search timings.
 ids={tuple(ref['metrics']['by_arm'][m]['8']['selected_ids']) for m in ('global_min','global_max')};records=[]
 for selected_ids in sorted(ids):
  ix=tuple(d.index[c] for c in selected_ids)
  for repeat in range(1,4):
   for direction in ('min','max'):
    for algo in ALGORITHMS[repeat-1:]+ALGORITHMS[:repeat-1]:
     t=time.perf_counter();groups,conflicts=build_group_tables(d,ix);bt=time.perf_counter()-t;t=time.perf_counter()
     r=full_permutation_extreme(d,ix,groups,conflicts,direction) if algo=='full_permutation' else exact_dfs_extreme(d,ix,groups,conflicts,direction,algo=='group_bound')
     records.append({'ids':list(selected_ids),'direction':direction,'algorithm':algo,'repeat':repeat,'table_seconds':bt,'search_seconds':time.perf_counter()-t,**r})
 write(out/f'{d.dataset}-fixed-diagnostic.json',records)

def main():
 p=argparse.ArgumentParser();p.add_argument('--s2',type=Path,required=True);p.add_argument('--primary',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--probe',choices=DATASETS);p.add_argument('--global-max-correction',action='store_true');a=p.parse_args()
 if a.probe:
  t=time.perf_counter();c=time.process_time();d,r=load(a.s2,a.probe,a.primary)
  write(a.out,{'dataset':a.probe,'wall_seconds':time.perf_counter()-t,'cpu_seconds':time.process_time()-c,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'provenance':d.provenance});return
 a.out.mkdir(parents=True,exist_ok=True);assert not (a.out/'environment.json').exists()
 write(a.out/'environment.json',environment());started=time.time()
 for n in DATASETS:
  for rep in (() if a.global_max_correction else range(1,4)):
   subprocess.run([sys.executable,__file__,'--s2',str(a.s2),'--primary',str(a.primary),'--out',str(a.out/f'load-{n}-{rep}.json'),'--probe',n],check=True)
  d,r=load(a.s2,n,a.primary);print('loaded',n,d.provenance['counts'],flush=True)
  if a.global_max_correction:stage_b(d,r,a.out/'b',('global_max',),False)
  else:stage_a(d,r,a.out/'a');stage_b(d,r,a.out/'b')
  del d,r
 write(a.out/'complete.json',{'status':'COMPLETE','wall_seconds_including_load_and_checks':time.time()-started,'completed_unix':time.time()})
if __name__=='__main__':main()
