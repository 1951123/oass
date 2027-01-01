"""Independent arithmetic checks against frozen raw observations (no database)."""
import argparse,collections,itertools,math,statistics
from common import *

def source(runtime,stem):
 paths=[runtime/'runs'/(stem+'.jsonl')] if runtime else sorted((ROOT/'evidence').glob(stem+'-*.jsonl.gz'))
 assert paths,stem
 for path in paths:yield from rows(path)

def check(runtime,include_timing=True):
 input_summary=json.loads((ROOT/'evidence/train-input-summary.json').read_text());h=hashlib.sha256();occurrences=0
 for path in sorted((ROOT/'evidence').glob('train-occurrences-*.jsonl.gz')):
  with gzip.open(path,'rb') as f:
   for line in f:h.update(line);occurrences+=1
 assert occurrences==100000 and h.hexdigest()==input_summary['occurrence_storage']['uncompressed_jsonl_sha256']
 p=protocol();sample=p['timing']['sample'];arms=p['orders'];ws={q['query_id']:q for q in workload()};oid={int(x['oid']):x['relname'] for x in json.loads((ROOT/'evidence/environment.json').read_text())['relations'] if x['relkind']=='r' and x['relname'] in COLS}
 sample_ids={z['query_id'] for z in sample};rawplans={};metrics={(x['query_id'],x['arm']):x for x in source(None,'plan-metrics')};n=0;summary=json.loads((ROOT/'evidence/natural-summary.json').read_text());base_errors=collections.defaultdict(list);join_errors=collections.defaultdict(list)
 truth={x['task_id']:x['truth'] for x in source(runtime,'test-local-truth')}
 def rootjoin(plan):
  queue=[plan]
  while queue:
   x=queue.pop(0)
   if x['Node Type'] in ['Hash Join','Merge Join','Nested Loop']:return x
   queue.extend(x.get('Plans',[]))
  raise AssertionError('missing join')
 for a in arms:
  seen=set()
  for x in source(runtime,'natural-'+a):
   q=x['query_id'];assert q not in seen;seen.add(q);assert x['status']=='ok';plan=x['response'][0]['Plan'];m=metrics[q,a];assert digest(physical(plan))==x['physical_sha256']==m['physical_sha256'];n+=1
   if q in sample_ids:rawplans[q,a]=plan
   e=abs(math.log(max(1,rootjoin(plan)['Plan Rows']))-math.log(max(1,ws[q]['truth'])));assert math.isclose(e,m['join_log_error'],abs_tol=1e-12);join_errors[a].append(e)
   for b in x['response'][0]['ESS Diagnostics']['Events']:
    if b['type']!='base_estimate':continue
    t=oid[int(b['relation_oid'])];cond=' AND '.join(ws[q]['predicate_groups'][t]) or 'TRUE';sql=f'SELECT * FROM public.{t} WHERE {cond};';tid=t+':'+hashlib.sha256(sql.encode()).hexdigest();assert truth[tid]==m['base'][t]['truth']
    if ws[q]['predicate_groups'][t]:base_errors[a].append(abs(math.log(max(1,b['rows_postclamp']))-math.log(max(1,truth[tid]))))
  assert seen==set(ws)
  assert math.isclose(statistics.mean(join_errors[a]),summary['arms'][a]['final_join_MALE'],abs_tol=1e-12)
  assert math.isclose(statistics.mean(base_errors[a]),summary['arms'][a]['local_task_MALE'],abs_tol=1e-12)
 changed={q for q in ws if len({metrics[q,a]['physical_sha256'] for a in arms})>1};assert len(changed)==summary['any_arm_physical_changes']
 sizes={'changed':min(128,len(changed)),'unchanged':min(384,10000-len(changed))}
 missing=512-sum(sizes.values())
 for h,N in [('changed',len(changed)),('unchanged',10000-len(changed))]:
  add=min(missing,N-sizes[h]);sizes[h]+=add;missing-=add
 for h,wanted in sizes.items():
  population=changed if h=='changed' else set(ws)-changed;expected=set(sorted(population,key={q:i for i,q in enumerate(p['sample_ranks'])}.__getitem__)[:wanted]);actual={x['query_id'] for x in sample if x['stratum']==h};assert expected==actual
 assert math.isclose(math.fsum(x['weight'] for x in sample),10000)
 out={'natural_raw_records':n,'natural_independent_MALE_equal':True,'sample_independently_reconstructed':True}
 if not include_timing:return out
 events={}
 for x in source(runtime,'timing-events'):
  key=x['query_id'],x['arm'],x['phase'];assert key not in events;events[key]=x
  if x['phase']>0 and x['status']=='ok':assert same_plan(rawplans[key[:2]],x['response'][0]['Plan']) and x['execution_ms']==x['response'][0]['Execution Time']
 medians={}
 for s in sample:
  q=s['query_id'];cost={}
  for a in arms:
   w=events.get((q,a,0));t=[events.get((q,a,i)) for i in (1,2,3)]
   if w and w.get('truth_equal') and w.get('status')=='ok' and all(v and v.get('status')=='ok' and v.get('same_as_frozen') for v in t):cost[a]=sorted(v['response'][0]['Execution Time'] for v in t)[1]
  if len(cost)==13:medians[q]=cost
 ts=json.loads((ROOT/'evidence/timing-summary.json').read_text());assert len(medians)==ts['common_complete'];weight={s['query_id']:s['weight'] for s in sample};total={a:math.fsum(weight[q]*v[a]/1000 for q,v in medians.items()) for a in arms}
 for a in arms:assert math.isclose(total[a],ts['arms'][a]['weighted_execution_seconds'],rel_tol=1e-12)
 for pair in ts['pairs']:
  a,b=pair['a'],pair['b'];assert math.isclose(total[b]-total[a],pair['delta_B_minus_A_weighted_seconds'],abs_tol=1e-8)
  if len(medians)==512:
   delta={q:(c[b]-c[a]) for q,c in medians.items()};v=0
   for h in {s['stratum'] for s in sample}:
    ss=[s for s in sample if s['stratum']==h];N=ss[0]['N_h'];nh=len(ss);y=[delta[s['query_id']] for s in ss];mu=math.fsum(y)/nh;s2=math.fsum((z-mu)**2 for z in y)/(nh-1) if nh>1 else 0;v+=(N/10000)**2*(N-nh)/N*s2/nh
   assert math.isclose(math.sqrt(v),pair['paired_mean_delta_ms_interval']['se'],rel_tol=1e-12,abs_tol=1e-12)
 riskset=['C','D']+[f'R{i}' for i in range(1,9)];diff={q:float(v['D']>2*min(v[a] for a in riskset))-sum(v[f'R{i}']>2*min(v[a] for a in riskset) for i in range(1,9))/8 for q,v in medians.items()}
 if len(medians)==512:
  value=math.fsum(weight[q]*z for q,z in diff.items())/10000;assert math.isclose(value,ts['D_minus_eight_random_gt2']['estimate'],abs_tol=1e-14)
  variance=0
  for h in {s['stratum'] for s in sample}:
   ss=[s for s in sample if s['stratum']==h];N=ss[0]['N_h'];nh=len(ss);y=[diff[s['query_id']] for s in ss]
   variance+=(N/10000)**2*(1-nh/N)*statistics.variance(y)/nh if nh>1 else 0
  assert math.isclose(math.sqrt(variance),ts['D_minus_eight_random_gt2']['se'],rel_tol=1e-12,abs_tol=1e-14)
  for a in arms:
   ordered=sorted((v[a],weight[q]) for q,v in medians.items())
   for label,fraction in [('p50',.5),('p95',.95),('p99',.99)]:
    cumulative=0
    for elapsed,w in ordered:
     cumulative+=w
     if cumulative>=fraction*10000:break
    assert elapsed==ts['arms'][a]['time_ms'][label]
  for threshold in (2,5,10):
   span=math.fsum(weight[q] for q,v in medians.items() if max(v[a] for a in riskset)/min(v[a] for a in riskset)>threshold)/10000
   assert math.isclose(span,ts['same_set_sensitivity'][0]['thresholds'][str(threshold)]['weighted_fraction'],abs_tol=1e-13)
   for a in riskset:
    risk=math.fsum(weight[q] for q,v in medians.items() if v[a]/min(v[b] for b in riskset)>threshold)/10000
    assert math.isclose(risk,ts['arms'][a]['same_set_risk'][str(threshold)]['weighted_fraction'],abs_tol=1e-13)
  concentration=json.loads((ROOT/'evidence/concentration.json').read_text())
  ranked=sorted(medians,key=lambda q:(-weight[q]*(medians[q]['C']-medians[q]['D']),q))
  assert ranked==concentration['ranked_query_ids']
  net=math.fsum(weight[q]*(medians[q]['C']-medians[q]['D'])/1000 for q in ranked)
  assert math.isclose(net,concentration['net_seconds'],abs_tol=1e-9)
  for k in (1,10,100):
   saved=math.fsum(weight[q]*(medians[q]['C']-medians[q]['D'])/1000 for q in ranked[:k])
   assert math.isclose(saved,concentration['top_'+str(k)]['seconds'],abs_tol=1e-9)
  for k in (1,10):
   keep=set(ranked[k:]);c=d=0
   for h in {s['stratum'] for s in sample}:
    ss=[s for s in sample if s['stratum']==h and s['query_id'] in keep];N=ss[0]['N_h']
    c+=N*math.fsum(medians[s['query_id']]['C'] for s in ss)/len(ss)/1000
    d+=N*math.fsum(medians[s['query_id']]['D'] for s in ss)/len(ss)/1000
   assert math.isclose(c-d,concentration['omit_'+str(k)]['net_seconds'],abs_tol=1e-9)
  out['independent_tail_risk_and_concentration_equal']=True
 out.update(timing_raw_records=len(events),common_complete=len(medians),raw_plan_certification_equal=True,independent_weighted_totals_and_paired_CI_equal=True,same_set_risk_excludes_other_sets=True)
 return out

if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--runtime',type=Path);a.add_argument('--natural-only',action='store_true');x=a.parse_args();result=check(x.runtime,not x.natural_only);write_json(ROOT/'evidence/verification.json',result);print(result)
