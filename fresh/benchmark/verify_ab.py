"""Independent candidate correspondence and direct occurrence witness replay, outside timing."""
import argparse,collections,json,math,time
from pathlib import Path
import numpy as np
from common import write
from run import DATASETS,load

def direct_replay(d,order):
 # Per-occurrence acceptance, independent of oracle group tables/orientation DFS.
 n=len(d.truth);taken=np.zeros((n,len(d.ids)),dtype=bool);occupied=np.zeros((n,max(max(e) for e in d.endpoint_indices)+1),bool)
 for cid in order:
  j=d.index[cid];u,v=d.endpoint_indices[j];yes=d.eligible[:,j]&~occupied[:,u]&~occupied[:,v];taken[:,j]=yes;occupied[yes,u]=occupied[yes,v]=True
 remain=d.base_sel.copy();product=np.ones(n)
 for j in range(len(d.ids)):
  yes=taken[:,j];remain[yes]/=d.simple[yes,j];product[yes]*=d.stat[yes,j]
 raw=d.rel_tuples*(product*remain);empty=~taken.any(axis=1);raw[empty]=d.baseline_raw[empty]
 loss=np.abs(np.log(np.minimum(np.maximum(np.rint(raw),1),1e100))-np.log(np.maximum(d.truth,1)))
 return math.fsum(float(x) for x in loss)

def run(s2,primary,runtime,out,global_max_correction=False):
 records={};totalpairs=set();sets=set();byset=collections.defaultdict(set)
 for n in DATASETS:
  started=time.monotonic();d,ref=load(s2,n,primary);groups=collections.defaultdict(list)
  a_checks=0
  for ap in (runtime/'a').glob(n+'-*.json'):
   ar=json.loads(ap.read_text());method=ar['method'];source='joint_greedy' if method=='reorder' else method
   wanted=ref['metrics']['by_arm'][source]['8'];actual=ar['result']['budgets']['8']
   assert actual['ids']==wanted['selected_ids'] and actual['insertion_order']==wanted['insertion_order']
   if method.startswith('global_'):
    metrics=ref['metrics']['by_selected_ids']['|'.join(actual['ids'])]
    for k in ('minimum','maximum'):assert ar['result']['final_shared_witnesses'][k+'_order_ids']==metrics['shared_'+k+'_order_ids']
   extra=ar['delivery_extra']['seconds'] if ar['delivery_extra'] else 0
   assert ar['delivery_seconds']==ar['selection_seconds']+extra
   a_checks+=1
  assert a_checks==(0 if global_max_correction else 21)
  for p in (runtime/'b').glob(n+'-*.json'):
   r=json.loads(p.read_text())
   if not isinstance(r,dict):continue
   for rd in r['rounds']:
    for c in rd['candidate_scores']:groups[(r['direction'],tuple(c['selected_ids']))].append((r['method'],r['repeat'],c))
  fixed=[] if global_max_correction else json.loads((runtime/'b'/f'{n}-fixed-diagnostic.json').read_text());fg=collections.defaultdict(list)
  for x in fixed:fg[(tuple(x['ids']),x['direction'])].append(x)
  for rr in fg.values():
   assert len(rr)==9 and len({x['objective_sum'] for x in rr})==len({tuple(x['witness_ids']) for x in rr})==1
  errors=[];witnesses={};nr=0;entries=[]
  for (direction,ids),rows in sorted(groups.items()):
   assert len(rows)==9 and {(a,b) for a,b,c in rows}=={(a,b) for a in ('full_permutation','orientation_dfs','group_bound') for b in (1,2,3)}
   values={c['objective_sum'] for a,b,c in rows};w={tuple(c['witness_ids']) for a,b,c in rows};assert len(values)==len(w)==1
   witness=next(iter(w));value=next(iter(values));assert sorted(witness)==list(ids)
   if witness not in witnesses:witnesses[witness]=direct_replay(d,witness)
   error=abs(witnesses[witness]-value);assert error<1e-9,(n,direction,ids,error);errors.append(error);nr+=len(rows)
   totalpairs.add((n,direction,ids));sets.add((n,ids));byset[(n,ids)].add(direction)
   entries.append({'direction':direction,'ids':list(ids),'witness':list(witness),'objective_sum':value,'direct_replay_absolute_error':error,'all_nine_records_equal':True})
  records[n]={'status':'PASS','fixed_set_diagnostic_records_checked':len(fixed),'delivery_records_checked':a_checks,'objective_set_pairs':len(groups),'algorithm_repeat_candidate_records':nr,'distinct_direct_witness_replays':len(witnesses),'max_absolute_direct_replay_error':max(errors),'records':entries,'seconds':time.monotonic()-started};print(n,len(groups),max(errors),flush=True)
 write(out,{'datasets':records,'objective_set_pairs':len(totalpairs),'distinct_sets':len(sets),'sets_under_both_objectives':sum(len(v)==2 for v in byset.values()),'binary64_direct_replay_tolerance':1e-9,'criterion':'exact scores and lex witnesses identical across all three complete algorithms and repetitions; independent per-occurrence replay tolerance only'})
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for k in ('s2','primary','runtime','out'):p.add_argument('--'+k,type=Path,required=True)
 p.add_argument('--global-max-correction',action='store_true');a=p.parse_args();run(a.s2,a.primary,a.runtime,a.out,a.global_max_correction)
