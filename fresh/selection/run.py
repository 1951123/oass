"""Standalone S3 Train selection. Only inputs: fresh S2 and recovered S1 sample."""
import argparse,json,time,resource,subprocess,platform
from pathlib import Path
import numpy as np
import baselines
from common import digest,sha,write
from data import Data,load_sample
from graphs import iter_maximal_matchings
from selection import (BUDGETS,Stage2Scorer,run_objective_method,joint_greedy,select_statadvisor,
                       selected_set_metrics,full_permutation_extrema,orientation_extrema)
METHODS=('cords','statadvisor','joint_greedy','nominal','local_min','global_min','global_max','local_max')

def source_identity():
 here=Path(__file__).resolve().parent
 try:revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=here,text=True,stderr=subprocess.DEVNULL).strip()
 except subprocess.CalledProcessError:revision=None
 return {'git_sha':revision,
         'files':{name:sha(here/name) for name in ('run.py','data.py','selection.py','graphs.py','baselines.py','common.py')},'protocol_sha256':sha(here/'protocol.json'),
         'python':platform.python_version(),'numpy':np.__version__}

def select_cords(data,s1,spec):
 sample,numeric,identity=load_sample(s1,spec,data.dataset)
 scores=baselines.cords_scores(sample,data.endpoints,numeric_columns=numeric,h=32)
 ranked=list(baselines.cords_ranked_selection(scores,len(data.ids)))
 return {str(b):{'ids':sorted(ranked[:b]),'insertion_order':ranked[:b],'actual_k':len(ranked[:b]),
          'stop_reason':'budget_reached' if len(ranked)>=b else 'positive_score_prefix_exhausted',
          'selection_objective_sum':None} for b in BUDGETS}, {'sample':identity,'scores':scores,'ranked_ids':ranked}

def finish(data,result):
 scorer=Stage2Scorer(data,iter_maximal_matchings);sets={};arms={};checks=[];diagnostic=[]
 for method,selections in result['selections'].items():
  arms[method]={}
  for b,selected in selections.items():
   ids=tuple(sorted(selected['ids']));indices=tuple(data.index[c] for c in ids);key='|'.join(ids)
   if key not in sets:
    sets[key]=selected_set_metrics(data,scorer,list(ids));m=sets[key]
    if len(ids)<=5:
     full=full_permutation_extrema(data,scorer,list(ids));orient=orientation_extrema(data,indices,scorer.fixed(indices))
     assert all(full[k]==orient[k] for k in ('minimum_sum','maximum_sum','minimum_order_ids','maximum_order_ids'))
     checks.append({'ids':list(ids),'full_permutations':full['permutation_count'],'orientation_count':orient['orientation_count'],
                    'values_and_lexicographic_witnesses_equal':True,**full})
   m=sets[key]
   order=selected['insertion_order'] if method=='joint_greedy' else m['shared_minimum_order_ids'] if method in ('local_min','global_min') else list(ids)
   value,_=scorer.score(indices,'priority',tuple(data.index[c] for c in order))
   selected['ids']=list(ids)
   # Stop cause is per-budget; reaching an early prefix is still budget-limited.
   selected['stop_reason']=selected.get('stop_reason') or 'budget_reached'
   identity={'dataset':data.dataset,'input_sha256':digest(result['input']),'method':method,'budget':int(b),'ids':list(ids),'deployment_order':order}
   arms[method][b]={'selected_ids':list(ids),'actual_k':len(ids),'insertion_order':selected['insertion_order'],
       'deployed_order_ids':order,'stop_reason':selected['stop_reason'],'set_id':'set-'+digest({'dataset':data.dataset,'ids':list(ids)}),
       'selection_id':'selection-'+digest(identity),'deployed_train_mae_sum':value,'deployed_train_mae_mean':value/len(data.truth),
       'selection_objective_sum':selected.get('objective_sum'),'canonical_train_mae_mean':m['z_canonical_mean'],
       'shared_min_sum':m['g_min_sum'],'shared_max_sum':m['g_max_sum'],'local_min_sum':m['f_min_sum'],'local_max_sum':m['f_max_sum']}
   if method=='joint_greedy':
    for rule,priority,loss in [('canonical',list(ids),m['z_canonical_sum']),('train-min',m['shared_minimum_order_ids'],m['g_min_sum'])]:
     diagnostic.append({'dataset':data.dataset,'method':method,'budget':int(b),'priority_rule':rule,'selected_ids':list(ids),'deployment_order_ids':priority,'train_mae_sum':loss,'train_mae_mean':loss/len(data.truth)})
   scorer.keep(indices)
 result['metrics']={'by_arm':arms,'by_selected_ids':sets,'unique_frozen_sets':len(sets)}
 result['small_set_full_permutation_crosscheck']=checks;result['joint_diagnostic_arms']=diagnostic

def run(args):
 started=time.monotonic();cpu=time.process_time();out=args.out;out.mkdir(parents=True,exist_ok=True)
 data=Data(args.s2_run,args.dataset)
 if args.historical_dmv_segments:data.historical_dmv_segments()
 path=out/(args.dataset+'.json');source=source_identity()
 identity={'s2':data.provenance,'s1_recovery_sha256':sha(args.s1_run/'recovered/recovery.json'),'s1_dataset_spec_sha256':sha(args.s1_spec)}
 # Load duration is measurement, not scientific input identity.
 identity['s2'].pop('load_seconds',None)
 if path.exists():
  result=json.loads(path.read_text());assert result['input']==identity and result['source']['files']==source['files'],'checkpoint input/source drift'
  if result.get('completed'):print('already complete',path);return
 else:result={'dataset':args.dataset,'input':identity,'source':source,'selections':{},'diagnostics':{},'method_timing':{},'sessions':[]}
 def save():write(path,result)
 for method in args.methods:
  if method in result['selections']:continue
  print(args.dataset,method,'started',flush=True);t=time.monotonic()
  if method=='cords':selected,diag=select_cords(data,args.s1_run,args.s1_spec)
  elif method=='statadvisor':
   selected,diag=select_statadvisor(data,baselines,args.statadvisor_budgets);selected={str(k):v for k,v in selected.items()}
  else:
   r=joint_greedy(data) if method=='joint_greedy' else run_objective_method(data,method)
   selected={str(b):r['budgets'][b] for b in BUDGETS};diag={k:v for k,v in r.items() if k!='budgets'}
  result['selections'][method]=selected;result['diagnostics'][method]=diag
  result['method_timing'][method]={'wall_seconds':time.monotonic()-t,'process_peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
  save();print(args.dataset,method,'completed',result['method_timing'][method],flush=True)
 finish(data,result)
 result['sessions'].append({'wall_seconds':time.monotonic()-started,'cpu_seconds':time.process_time()-cpu,'process_peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
 result['completed']=True;save();print(args.dataset,'COMPLETE',flush=True)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--s2-run',type=Path,required=True);p.add_argument('--s1-run',type=Path,required=True);p.add_argument('--s1-spec',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--dataset',choices=['census13','forest10','dmv11','power7'],required=True);p.add_argument('--methods',nargs='+',choices=METHODS,default=METHODS);p.add_argument('--historical-dmv-segments',action='store_true');p.add_argument('--statadvisor-budgets',nargs='+',type=int,choices=BUDGETS,default=BUDGETS);run(p.parse_args())
