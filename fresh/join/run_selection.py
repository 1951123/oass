"""Shared-B8 selection using the source study's unchanged scorers and Advisor adaptations."""
import argparse,collections,math,random,resource
import numpy as np
from common import *
from types import SimpleNamespace
S3=ROOT.parent/'selection'
sys.path.insert(0,str(S3))
import selection as stage2
import graphs as replay
import baselines
from graphs import iter_maximal_matchings
from data import Data
cords_scores=baselines.cords_scores
cords_ranked_selection=baselines.cords_ranked_selection
statadvisor_style_select=baselines.statadvisor_style_select

class LocalData(Data):
 def __init__(self,r):
  self.dataset='dmv11-three-table';self.catalog=protocol()['candidates'];self.ids=[x['candidate_id'] for x in self.catalog];assert self.ids==sorted(self.ids)
  self.index={cid:i for i,cid in enumerate(self.ids)}
  self.endpoints={x['candidate_id']:tuple(x['table']+'.'+c for c in x['columns']) for x in self.catalog}
  cols=sorted({c for edge in self.endpoints.values() for c in edge});ci={c:i for i,c in enumerate(cols)}
  self.endpoint_indices=[tuple(ci[c] for c in self.endpoints[cid]) for cid in self.ids]
  info=json.loads((ROOT/'evidence/train-input-summary.json').read_text());n=info['unique_tasks'];m=len(self.ids)
  self.rel_tuples=np.empty(n);self.base_sel=np.empty(n);self.baseline_raw=np.empty(n);self.truth=np.empty(n,dtype=np.int64)
  self.simple=np.full((n,m),np.nan);self.stat=np.full((n,m),np.nan);self.eligible=np.zeros((n,m),bool)
  self.query_ids=[];self.multiplicity=[]
  for i,q in enumerate(rows(r/'runs/train-v1/certified.jsonl.gz')):
   self.query_ids.append(q['query_id']);self.multiplicity.append(q['multiplicity']);b=q['baseline']
   self.rel_tuples[i]=b['rel_tuples'];self.base_sel[i]=b['selectivity'];self.baseline_raw[i]=b['nrows_preclamp'];self.truth[i]=q['truth_rows']
   for cid in q['eligible_candidate_ids']:
    j=self.index[cid];e=q['singleton'][cid];self.simple[i,j]=e['simple_sel'];self.stat[i,j]=e['stat_sel'];self.eligible[i,j]=True
  assert i+1==n
 def expanded(self):
  d=object.__new__(LocalData);d.__dict__=dict(self.__dict__)
  for field in ('rel_tuples','base_sel','baseline_raw','truth','simple','stat','eligible'):setattr(d,field,np.repeat(getattr(self,field),self.multiplicity,axis=0))
  return d

def statadvisor(data):
 positions={q:i for i,q in enumerate(data.query_ids)};calls=0;start=time.monotonic()
 def loss(qid,selected):
  nonlocal calls
  i=positions[qid];indices=tuple(sorted(data.index[cid] for cid in selected if data.eligible[i,data.index[cid]]));match=replay.greedy_matching(indices,indices,data.endpoint_indices)
  value=float(data.loss_vector(np.array([i]),match)[0]);calls+=1
  if calls%100000==0:print('statadvisor loss calls',calls,'seconds',time.monotonic()-start,flush=True)
  return value
 result=statadvisor_style_select(candidate_ids=data.ids,eligible_by_task={q:[data.ids[j] for j in np.flatnonzero(data.eligible[i])] for i,q in enumerate(data.query_ids)},weights=dict(zip(data.query_ids,data.multiplicity)),task_loss=loss,budget=8)
 insertion=list(dict.fromkeys(cid for g in result.selected_groups for cid in g))
 group_counts=collections.Counter()
 for q,g in result.task_groups.items():group_counts[g]+=data.multiplicity[positions[q]]
 return {'ids':sorted(result.selected),'insertion_order':insertion,'actual_k':len(result.selected),'stop_reason':'budget_reached' if len(result.selected)==8 else 'no_positive_feasible_fixed_benefit_group','selected_groups':[list(x) for x in result.selected_groups],'group_benefits':[{'ids':list(g),'benefit':v} for g,v in sorted(result.group_benefits.items())],'task_group_counts':[{'ids':list(g),'occurrences':n} for g,n in sorted(group_counts.items())],'loss_calls':calls}


def main():
 p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);p.add_argument('--s1',type=Path,required=True);a=p.parse_args();r=a.runtime
 data=LocalData(r);expanded=data.expanded();stage2.N=len(expanded.truth)
 out=r/'runs/train-v1/selections.json';result=json.loads(out.read_text()) if out.exists() else {'task_occurrences':len(expanded.truth),'unique_tasks':len(data.truth),'methods':{},'research_commit':os.popen('git rev-parse HEAD').read().strip(),'algorithm_source':'same-run S3 standalone ports','algorithm_files':{f:sha(S3/f) for f in ('selection.py','graphs.py','data.py','baselines.py')}}
 for method in protocol()['methods']:
  if method in result['methods']:continue
  start=time.monotonic();print('selection start',method,flush=True)
  if method=='cords':
   scores={};headers=json.loads((r/'runs/environment.json').read_text())['samples']
   for table in COLS:
    h=headers[table];values=json.loads(gzip.decompress((a.s1/'recovered'/(table+'-rows.json.gz')).read_bytes()))
    sample=SimpleNamespace(columns=[x['name'] for x in h['columns']],rows=values)
    scores.update(cords_scores(sample,{x['candidate_id']:tuple(x['columns']) for x in data.catalog if x['table']==table},numeric_columns={'reg_valid_date'},h=32))
   ids=list(cords_ranked_selection(scores,8));selected={'ids':ids,'insertion_order':ids,'actual_k':len(ids),'stop_reason':'budget_reached' if len(ids)==8 else 'positive_score_prefix_exhausted','scores':scores};trajectory=None
  elif method=='statadvisor':selected=statadvisor(data);trajectory=None
  else:
   trajectory=stage2.joint_greedy(expanded) if method=='joint_greedy' else stage2.run_objective_method(expanded,method)
   selected=dict(trajectory['budgets'][8]);selected['stop_reason']=trajectory['final_stop_reason']
  selection_seconds=time.monotonic()-start
  scorer=stage2.Stage2Scorer(expanded,iter_maximal_matchings)
  ids=selected['ids'];canonical=sorted(ids)
  metrics=stage2.selected_set_metrics(expanded,scorer,ids,selected['insertion_order'])
  deployed=(metrics['shared_minimum_order_ids'] if method in ['global_min','local_min'] else selected['insertion_order'] if method=='joint_greedy' else canonical)
  selected.update(deployment_order=deployed,canonical=canonical,per_table=dict(collections.Counter(next(x['table'] for x in data.catalog if x['candidate_id']==cid) for cid in ids)),set_id='set-'+digest(sorted(ids)),selection_id='selection-'+digest([method,sorted(ids),deployed,sha(r/'runs/train-v1/certified.jsonl.gz')]))
  result['methods'][method]={'selection':selected,'trajectory':trajectory,'metrics':metrics,'selection_seconds':selection_seconds,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'post_selection_scoring_seconds':time.monotonic()-start-selection_seconds}
  write_json(out,result);print('selection complete',method,len(ids),selection_seconds,'canonical',metrics['z_canonical_mean'],'min',metrics['g_min_mean'],flush=True)
 # Cross-check shared extrema and tie witnesses independently over all permutations
 checks={}
 for method in ['nominal','global_min']:
  x=result['methods'][method];scorer=stage2.Stage2Scorer(expanded,iter_maximal_matchings)
  full=stage2.full_permutation_extrema(expanded,scorer,x['selection']['ids']);m=x['metrics']
  assert full['minimum_sum']==m['g_min_sum'] and full['maximum_sum']==m['g_max_sum']
  assert full['minimum_order_ids']==m['shared_minimum_order_ids'] and full['maximum_order_ids']==m['shared_maximum_order_ids']
  checks[method]=full
 result['permutation_checks']=checks;write_json(out,result);write_json(ROOT/'evidence/selections.json',result)
 p0=protocol();n=result['methods']['nominal'];g=result['methods']['global_min']
 order={'NoExt':[],'A':n['selection']['canonical'],'B':n['metrics']['shared_minimum_order_ids'],'C':g['selection']['canonical'],'D':g['metrics']['shared_minimum_order_ids']}
 rng=random.Random(p0['random_seed'])
 for i in range(1,9):o=list(g['selection']['canonical']);rng.shuffle(o);order['R'+str(i)]=o
 p0['orders']=order;p0['selection_sha256']=sha(ROOT/'evidence/selections.json');p0['train_certified_sha256']=sha(r/'runs/train-v1/certified.jsonl.gz');p0['projected_orders']={a:{t:[cid for cid in o if next(x['table'] for x in data.catalog if x['candidate_id']==cid)==t] for t in COLS} for a,o in order.items()}
 write_json(ROOT/'protocol.json',p0)
 print('FROZEN', {a:o for a,o in order.items()},flush=True)
if __name__=='__main__':main()
