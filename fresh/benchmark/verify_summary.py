"""Independent recomputation of exported timing tables and forced-track accounting."""
import argparse,gzip,json,math
from pathlib import Path

def read(p):
 with gzip.open(p,'rt') as f:return json.load(f)
def rows(p):
 with gzip.open(p,'rt') as f:return [json.loads(x) for x in f]
def median(v):
 v=sorted(v);n=len(v);return v[n//2] if n%2 else (v[n//2-1]+v[n//2])/2

def verify_b(summary,records):
 groups={(x['dataset'],x['objective']) for x in summary}
 assert all((r['dataset'],r['direction']) in groups for r in records)
 coverage=[]
 for x in summary:
  rr=[r for r in records if r['dataset']==x['dataset'] and r['direction']==x['objective']]
  methods=('full_permutation','orientation_dfs','group_bound')
  times={m:{r['repeat']:r['selection_seconds'] for r in rr if r['method']==m} for m in methods}
  assert all(set(v)<={1,2,3} for v in times.values())
  assert len(rr)==sum(len(v) for v in times.values()),'duplicate repeats'
  assert all(r['verification']['status']=='PASS' for r in rr)
  complete=len(set.intersection(*(set(v) for v in times.values())))
  assert x['complete_repeats']==complete
  coverage.append({'dataset':x['dataset'],'objective':x['objective'],'complete_repeats':complete,'status':'COMPLETE' if complete==3 else 'INCOMPLETE','method_repeats':{m:len(v) for m,v in times.items()}})
  for m,v in times.items():assert x[m+'_median_seconds']==(median(list(v.values())) if v else None)
  for label,left,right in [('perm_over_dfs','full_permutation','orientation_dfs'),('dfs_over_bound','orientation_dfs','group_bound'),('perm_over_bound','full_permutation','group_bound')]:
   av={r['repeat']:r['selection_seconds'] for r in rr if r['method']==left};bv={r['repeat']:r['selection_seconds'] for r in rr if r['method']==right}
   expected=median([av[k]/bv[k] for k in sorted(av)]) if set(av)==set(bv)=={1,2,3} and all(v>0 for v in bv.values()) else None
   assert x[label]==expected,(x['dataset'],x['objective'],label)
 return coverage

def run(report,out):
 s=json.loads((report/'summary.json').read_text());e=report/'evidence';a=read(e/'stage-a-records.json.gz');b=read(e/'stage-b-records.json.gz');c=rows(e/'stage-c-rounds.jsonl.gz');cross=rows(e/'stage-c-cross.jsonl.gz')
 assert len(a)==84 and len(a)==s['A_records'] and len(b)==s['B_records']
 assert len(s['B'])==8 and len({(r['dataset'],r['objective']) for r in s['B']})==8
 for x in s['A']:
  rr=[r for r in a if r['dataset']==x['dataset'] and r['method']==x['method']];assert {r['repeat'] for r in rr}=={1,2,3}
  assert median([r['delivery_seconds'] for r in rr])==x['median_delivery_seconds']
  assert len({tuple(r['result']['budgets']['8']['ids']) for r in rr})==1
  for r in rr:
   if r['method']=='reorder':
    joint=next(z for z in a if z['dataset']==r['dataset'] and z['repeat']==r['repeat'] and z['method']=='joint_greedy');assert r['selection_seconds']==joint['selection_seconds']
 coverage=verify_b(s['B'],b)
 keys=[(r['dataset'],r['track'],r['repeat'],r['depth']) for r in c];assert len(keys)==len(set(keys))
 checks=0;unique={};partial=0
 for r in c:
  assert r['candidate_count_completed']==len(r['candidate_scores'])
  # Independent record-to-record agreement, including unfinished rounds' completed candidates.
  family=r['track'].replace('_unpruned','').replace('_group_bound','');prefix=tuple(r['selected_ids_after']) if r['status']!='complete' else tuple(x for x in r['selected_ids_after'] if x!=r['winner_id'])
  for cand in r['candidate_scores']:
   key=(r['dataset'],family,prefix,cand['candidate_id']);v=cand['objective_sum']
   if key in unique:assert unique[key]==v
   unique[key]=v;checks+=1
  if r['status']=='complete':
   assert r['candidate_count_completed']==r['candidate_count_expected'];assert len(r['selected_ids_after'])==r['depth']
   winner=min(r['candidate_scores'],key=lambda x:(x['objective_sum'],x['candidate_id']));assert winner['candidate_id']==r['winner_id'] and winner['objective_sum']==r['winner_objective_sum']
  else:
   partial+=1;assert r['winner_id'] is None
   assert not any(x['dataset']==r['dataset'] and x['track']==r['track'] and x['repeat']==r['repeat'] and x['depth']>r['depth'] for x in c)
 for x in cross:
  if x['status']!='complete':continue
  v=x['values'];chain=[v[k] for k in ('F_min_sum','G_min_sum','Z_canonical_sum','G_max_sum','F_max_sum')];assert all(l<=r+1e-9 for l,r in zip(chain,chain[1:]))
  for k in ('global_min_witness_ids','global_max_witness_ids'):assert sorted(x[k])==sorted(x['selected_ids'])
  assert x['local_min_delivery_reorder_seconds']==x['group_table_build_seconds']+x['global_min_exact_search_seconds']
 for x in s['C']:
  for rr in x['repetitions']:
   measured=[r for r in c if (r['dataset'],r['track'],r['repeat'])==(x['dataset'],x['track'],rr['repeat'])]
   assert rr['completed_depth']==max([r['depth'] for r in measured if r['status']=='complete'],default=0)
   assert math.isclose(rr['elapsed_including_timeout'],math.fsum(r['actual_round_seconds'] for r in measured),rel_tol=1e-14)
 out.write_text(json.dumps({'status':'PASS','A_records':len(a),'B_records':len(b),'B_coverage':coverage,'C_round_records':len(c),'C_partial_timeout_records':partial,'C_candidate_record_checks':checks,'C_unique_candidate_scores':len(unique),'cross_score_records':len(cross),'full_expected_forced_round_slots':4*6*3*12,'unattempted_suffix_slots':4*6*3*12-len(c),'arithmetic':'independent sorting median, paired raw durations and record-level checks; no summarizer imports'},indent=2)+'\n')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--report',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.report,a.out)
