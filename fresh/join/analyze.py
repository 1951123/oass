"""Offline Join/local estimates and predeclared stratified runtime comparisons."""
import argparse,collections,csv,math,statistics
import numpy as np
from common import *
def weighted(values,weights):
 if not values:return None
 ix=np.argsort(values,kind='stable');v=np.asarray(values,float)[ix];w=np.asarray(weights,float)[ix];cs=np.cumsum(w)
 return {'n':len(v),'weight_sum':float(cs[-1]),'min':float(v[0]),'mean':float(np.dot(v,w)/cs[-1]),'p50':float(v[np.searchsorted(cs,.50*cs[-1])]),'p95':float(v[np.searchsorted(cs,.95*cs[-1])]),'p99':float(v[np.searchsorted(cs,.99*cs[-1])]),'max':float(v[-1])}

def accesses(n):
 def clean(x):
  if isinstance(x,dict):return {k:clean(v) for k,v in x.items() if k!='Parent Relationship'}
  if isinstance(x,list):return [clean(v) for v in x]
  return x
 out=[clean(physical(n))] if n.get('Relation Name') else []
 for ch in n.get('Plans',[]):out.extend(accesses(ch))
 return sorted(out,key=digest)

def certified_times(warm,runs):
 if not warm or warm.get('status')!='ok' or not warm.get('truth_equal'):return None
 if len(runs)!=3 or not all(x is not None and x['status']=='ok' and x.get('same_as_frozen') for x in runs):return None
 return [x['execution_ms'] for x in runs]

PAIRS=[('A','D'),('A','B'),('C','D'),('A','C'),('B','D')]

def read(runtime,stem):
 paths=[runtime/'runs'/(stem+'.jsonl')] if runtime else sorted((ROOT/'evidence').glob(stem+'-*.jsonl.gz'))
 assert paths,stem
 for path in paths:yield from rows(path)

def save_rows(stem,records,size=10000):
 out=None;written=set()
 try:
  for i,x in enumerate(records):
   if i%size==0:
    if out:out.close()
    path=ROOT/'evidence'/f'{stem}-{i//size:03}.jsonl.gz';written.add(path)
    out=gzip.open(path,'wt')
   emit(out,x)
 finally:
  if out:out.close()
 for old in (ROOT/'evidence').glob(stem+'-[0-9]*.jsonl.gz'):
  if old not in written:old.unlink()

def interval(values,sample):
 """Mean difference, paired SRSWOR within strata; no missingness reweighting."""
 if any(x['query_id'] not in values for x in sample):return {'status':'incomplete_design_no_population_interval','estimate':None,'ci95':None}
 estimate=variance=0.;detail=[]
 for h in sorted({x['stratum'] for x in sample}):
  ss=[x for x in sample if x['stratum']==h];N=ss[0]['N_h'];n=len(ss)
  assert n==ss[0]['n_h'] and all(x['N_h']==N and x['n_h']==n for x in ss)
  y=[values[x['query_id']] for x in ss];mean=statistics.mean(y);s2=statistics.variance(y) if n>1 else None
  if n<N and s2 is None:return {'status':'insufficient_stratum_sample','estimate':None,'ci95':None}
  term=(N/10000)**2*(1-n/N)*(s2 or 0)/n
  estimate+=N/10000*mean;variance+=term
  detail.append({'stratum':h,'N':N,'n':n,'mean':mean,'sample_variance':s2,'variance_term':term})
 se=math.sqrt(variance)
 return {'status':'paired_stratified_normal_approximation','estimate':estimate,'se':se,'ci95':[estimate-1.96*se,estimate+1.96*se],'strata':detail,'caveat':'finite-population query sampling only; conditional on eight frozen random orders, measured medians and one host run; sparse/zero sample variance is not proof of zero uncertainty'}

def loss(estimate,truth):return abs(math.log(max(1,estimate)/max(1,truth)))
def quantiles(v):
 return {'n':len(v),'mean':statistics.mean(v),'p50':float(np.percentile(v,50)),'p95':float(np.percentile(v,95)),'p99':float(np.percentile(v,99)),'max':max(v)} if v else {'n':0}

def natural(runtime):
 start=time.monotonic();p=protocol();ws={x['query_id']:x for x in workload()};truth={x['task_id']:x for x in read(runtime,'test-local-truth')};env=json.loads((ROOT/'evidence/environment.json').read_text());oids={int(x['oid']):x['relname'] for x in env['relations'] if x['relkind']=='r' and x['relname'] in COLS}
 plans={};metrics=[];byarm={};summary={'arms':{},'comparisons':[]}
 for arm in p['orders']:
  current=[];armplans={}
  for x in read(runtime,'natural-'+arm):
   qid=x['query_id'];q=ws[qid];d={'query_id':qid,'arm':arm,'status':x['status'],'truth':q['truth']}
   assert qid not in armplans and x['sql_sha256']==q['sql_sha256']
   armplans[qid]=None
   if x['status']=='ok':
    plan=x['response'][0]['Plan'];events=x['response'][0]['ESS Diagnostics']['Events'];base={}
    for e in events:
     if e['type']!='base_estimate':continue
     table=oids[int(e['relation_oid'])];assert table not in base
     cond=' AND '.join(q['predicate_groups'][table]) or 'TRUE';sql='SELECT * FROM public.'+table+' WHERE '+cond+';';tid=table+':'+hashlib.sha256(sql.encode()).hexdigest();t=truth[tid]['truth']
     base[table]={'plan_rows':e['rows_postclamp'],'preclamp':e['nrows_preclamp'],'truth':t,'nonempty_predicate_group':bool(q['predicate_groups'][table]),'log_error':loss(e['rows_postclamp'],t)}
    assert set(base)==set(COLS)
    j=finaljoin(plan);assert j
    d.update(base=base,join_rows=j['Plan Rows'],join_log_error=loss(j['Plan Rows'],q['truth']),natural_total_cost=plan['Total Cost'],physical_sha256=digest(physical(plan)),logical_sha256=digest(logical(plan)))
    assert d['physical_sha256']==x['physical_sha256'];armplans[qid]=plan
   current.append(d)
  assert len(current)==10000 and set(armplans)==set(ws)
  plans[arm]=armplans;byarm[arm]={x['query_id']:x for x in current};metrics.extend(current);good=[x for x in current if x['status']=='ok']
  summary['arms'][arm]={'n':len(current),'ok':len(good),'final_join_MALE':statistics.mean(x['join_log_error'] for x in good),'final_join_Q_error':quantiles([math.exp(x['join_log_error']) for x in good]),'local':{}}
  for t in COLS:
   v=[x['base'][t] for x in good];non=[x for x in v if x['nonempty_predicate_group']]
   summary['arms'][arm]['local'][t]={'all_occurrences':len(v),'all_MALE':statistics.mean(x['log_error'] for x in v),'nonempty_occurrences':len(non),'nonempty_MALE':statistics.mean(x['log_error'] for x in non),'Q_error':quantiles([math.exp(x['log_error']) for x in v])}
  local=[b for x in good for b in x['base'].values() if b['nonempty_predicate_group']]
  summary['arms'][arm]['nonempty_local_occurrences']=len(local);summary['arms'][arm]['local_task_MALE']=statistics.mean(x['log_error'] for x in local)
 pair_rows=[]
 for a,b in PAIRS+[('NoExt',a) for a in p['orders'] if a!='NoExt']:
  pp=[]
  for qid in ws:
   pa,pb=plans[a][qid],plans[b][qid]
   if pa is None or pb is None:continue
   ma,mb=byarm[a][qid],byarm[b][qid]
   d={'query_id':qid,'a':a,'b':b,**compare_plans(pa,pb),'access_changed':accesses(pa)!=accesses(pb),'final_join_rows_changed':ma['join_rows']!=mb['join_rows'],'base_rows_changed':{t:ma['base'][t]['plan_rows']!=mb['base'][t]['plan_rows'] for t in COLS}}
   pp.append(d);pair_rows.append(d)
  s={'a':a,'b':b,'n':len(pp),'denominator':10000}
  for k in ['physical_changed','logical_join_changed','access_changed','final_join_rows_changed','join_estimate_changed','join_algorithm_changed','join_comparison_complete','matched_join_nodes','unmatched_join_nodes_a','unmatched_join_nodes_b','join_child_side_swapped']:s[k]=sum(x[k] for x in pp)
  s['base_rows_changed']={t:sum(x['base_rows_changed'][t] for x in pp) for t in COLS};s['physical_changed_base_equal']=sum(x['physical_changed'] and not any(x['base_rows_changed'].values()) for x in pp)
  summary['comparisons'].append(s)
 summary.update(observations=len(metrics),occurrences=len(ws),unique_sql=len({q['sql_sha256'] for q in ws.values()}),any_arm_physical_changes=sum(len({byarm[a][q]['physical_sha256'] for a in p['orders']})>1 for q in ws),analysis_seconds=time.monotonic()-start)
 save_rows('plan-metrics',metrics);save_rows('plan-pairs',pair_rows);write_json(ROOT/'evidence/natural-summary.json',summary);return summary

def timing(runtime):
 start=time.monotonic();p=protocol();sample=p['timing']['sample'];arms=list(p['orders']);riskarms=p['analysis']['risk_set'];events={};counts=collections.Counter();wall=server=planning=0.
 for x in read(runtime,'timing-events'):
  k=(x['query_id'],x['arm'],x['phase']);assert k not in events;events[k]=x
  counts[x['status']]+=1;wall+=x.get('wall_seconds',0);server+=x.get('execution_ms',0)/1000;planning+=x.get('planning_ms',0)/1000
 plans={(x['query_id'],x['arm']):x for x in read(None,'plan-metrics')}
 records=[]
 for s in sample:
  q=s['query_id'];d={**s,'arms':{},'complete':True}
  for arm in arms:
   warm=events.get((q,arm,0));runs=[events.get((q,arm,i)) for i in [1,2,3]];ts=certified_times(warm,runs);ok=ts is not None
   a={'complete':ok,'statuses':dict(collections.Counter(x['status'] if x else 'not_started' for x in [warm]+runs))}
   if ok:
    assert min(ts)>0;a.update(median_ms=statistics.median(ts),execution_ms=ts,planning_ms=[x['planning_ms'] for x in runs],within_arm_max_min=max(ts)/min(ts),physical_sha256=plans[q,arm]['physical_sha256'])
   d['arms'][arm]=a;d['complete'] &= ok
  if d['complete']:
   rt=[d['arms'][a]['median_ms'] for a in riskarms];m=min(rt);d.update(same_set_min_ms=m,same_set_max_min=max(rt)/m,same_set_range_ms=max(rt)-m,same_set_physical_change=len({d['arms'][a]['physical_sha256'] for a in riskarms})>1)
   for a in riskarms:d['arms'][a]['same_set_R']=d['arms'][a]['median_ms']/m
  records.append(d)
 good=[x for x in records if x['complete']];w=[x['weight'] for x in good];sw=sum(w)
 out={'expected_events':512*13*4,'recorded_events':len(events),'actual_warmup_calls':sum(x['phase']==0 and 'wall_seconds' in x for x in events.values()),'actual_timing_calls':sum(x['phase']>0 and 'wall_seconds' in x for x in events.values()),'status_counts':dict(counts),'sample_size':512,'common_complete':len(good),'complete_weight':sw,'scope':'stratified_population_estimate' if len(good)==512 else 'weighted_complete_subset_not_population','statement_wall_seconds':wall,'server_execution_seconds':server,'server_planning_seconds':planning,'arms':{},'pairs':[],'coverage':[]}
 for h in ['changed','unchanged']:
  for a in arms:
   rr=[x for x in records if x['stratum']==h];out['coverage'].append({'stratum':h,'arm':a,'n':len(rr),'complete':sum(x['arms'][a]['complete'] for x in rr),'statuses':dict(sum((collections.Counter(x['arms'][a]['statuses']) for x in rr),collections.Counter()))})
 for a in arms:
  v=[x['arms'][a]['median_ms'] for x in good];out['arms'][a]={'time_ms':weighted(v,w),'weighted_execution_seconds':sum(x*y for x,y in zip(v,w))/1000,'within_arm_max_min':weighted([x['arms'][a]['within_arm_max_min'] for x in good],w)}
  if a in riskarms:out['arms'][a]['same_set_risk']={str(t):{'raw_count':sum(x['arms'][a]['same_set_R']>t for x in good),'weighted_fraction':sum(x['weight']*(x['arms'][a]['same_set_R']>t) for x in good)/sw if sw else None} for t in [2,5,10]}
 for a,b in PAIRS:
  delta={x['query_id']:x['arms'][b]['median_ms']-x['arms'][a]['median_ms'] for x in good};ci=interval(delta,sample);wa=out['arms'][a]['weighted_execution_seconds'];wb=out['arms'][b]['weighted_execution_seconds']
  changes=[x for x in good if x['arms'][a]['physical_sha256']!=x['arms'][b]['physical_sha256']]
  d={'a':a,'b':b,'n':len(good),'delta_B_minus_A_weighted_seconds':wb-wa,'relative_reduction_vs_A':1-wb/wa if wa else None,'paired_mean_delta_ms_interval':ci,'workload_delta_seconds_ci95':[v*10 for v in ci['ci95']] if ci['ci95'] is not None else None,'A_over_B':weighted([x['arms'][a]['median_ms']/x['arms'][b]['median_ms'] for x in good],w),'B_faster_tie_slower':[sum(v<0 for v in delta.values()),sum(v==0 for v in delta.values()),sum(v>0 for v in delta.values())],'weighted_B_faster_tie_slower':[sum(x['weight']*(delta[x['query_id']]<0) for x in good)/sw if sw else None,sum(x['weight']*(delta[x['query_id']]==0) for x in good)/sw if sw else None,sum(x['weight']*(delta[x['query_id']]>0) for x in good)/sw if sw else None],'plan_change_sample_n':len(changes),'plan_change_weight':sum(x['weight'] for x in changes),'plan_change_delta_seconds':sum(x['weight']*delta[x['query_id']]/1000 for x in changes),'same_plan_delta_seconds':sum(x['weight']*delta[x['query_id']]/1000 for x in good if x not in changes)}
  out['pairs'].append(d)
 risk=[]
 for label,pred in [('all',lambda x:True),('same_set_plan_changed',lambda x:x['same_set_physical_change']),('same_set_plan_unchanged',lambda x:not x['same_set_physical_change'])]:
  rr=[x for x in good if pred(x)];ww=[x['weight'] for x in rr];weight=sum(ww)
  risk.append({'scope':label,'n':len(rr),'weight':weight,'max_min':weighted([x['same_set_max_min'] for x in rr],ww),'range_ms':weighted([x['same_set_range_ms'] for x in rr],ww),'thresholds':{str(t):{'raw_count':sum(x['same_set_max_min']>t for x in rr),'weighted_fraction':sum(x['weight']*(x['same_set_max_min']>t) for x in rr)/weight if weight else None} for t in [2,5,10]},'gt2_absolute_range_controls':{str(m):sum(x['weight']*(x['same_set_max_min']>2 and x['same_set_range_ms']>=m) for x in rr)/weight if weight else None for m in [1,10,100]}})
 out['same_set_sensitivity']=risk
 indicators={x['query_id']:float(x['arms']['D']['same_set_R']>2)-sum(x['arms'][a]['same_set_R']>2 for a in riskarms if a.startswith('R'))/8 for x in good}
 riskci=interval(indicators,sample);out['D_minus_eight_random_gt2']=riskci
 out['D_minus_random_risk_percentage_points']={'estimate':riskci['estimate']*100 if riskci['estimate'] is not None else None,'ci95':[v*100 for v in riskci['ci95']] if riskci['ci95'] is not None else None}
 # Descriptive cases: both signs, never used to select or alter experiment arms.
 ws={x['query_id']:x for x in workload()};cases=[]
 for sign in [1,-1]:
  candidates=[x for x in good if sign*(x['arms']['A']['median_ms']-x['arms']['D']['median_ms'])>0 and x['arms']['A']['physical_sha256']!=x['arms']['D']['physical_sha256']]
  for x in sorted(candidates,key=lambda x:-abs(x['arms']['A']['median_ms']-x['arms']['D']['median_ms']))[:3]:
   q=x['query_id'];cases.append({'query_id':q,'sign':'D_faster' if sign==1 else 'D_slower','sql':ws[q]['sql'],'truth':ws[q]['truth'],'stratum':x['stratum'],'A':{'timing':x['arms']['A'],'estimates':plans[q,'A']},'D':{'timing':x['arms']['D'],'estimates':plans[q,'D']}})
 def tree(node,depth=0):
  label=node['Node Type']
  if node.get('Relation Name'):label+=' '+node['Relation Name']
  if node.get('Index Name'):label+=' ['+node['Index Name']+']'
  label+='; Plan Rows='+str(node['Plan Rows'])
  lines=['  '*depth+label]
  for child in node.get('Plans',[]):lines.extend(tree(child,depth+1))
  return lines
 case_ids={x['query_id'] for x in cases}
 for arm in ['A','D']:
  for raw in read(runtime,'natural-'+arm):
   if raw['query_id'] in case_ids:
    case=next(x for x in cases if x['query_id']==raw['query_id']);case[arm]['plan_tree']=tree(raw['response'][0]['Plan'])
 out['analysis_seconds']=time.monotonic()-start
 save_rows('timing-medians',records);write_json(ROOT/'evidence/timing-summary.json',out);write_json(ROOT/'evidence/cases.json',cases)
 with (ROOT/'runtime-comparisons.csv').open('w') as f:
  fields=['a','b','n','delta_B_minus_A_weighted_seconds','relative_reduction_vs_A','workload_delta_seconds_ci95','plan_change_sample_n','plan_change_delta_seconds','same_plan_delta_seconds'];wri=csv.DictWriter(f,fieldnames=fields,lineterminator="\n");wri.writeheader();wri.writerows({k:x[k] for k in fields} for x in out['pairs'])
 return out

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--runtime',type=Path);ap.add_argument('--stage',choices=['natural','timing','all'],default='all');a=ap.parse_args()
 if a.stage in ['natural','all']:print(json.dumps(natural(a.runtime),ensure_ascii=False))
 if a.stage in ['timing','all']:print(json.dumps(timing(a.runtime),ensure_ascii=False))
if __name__=='__main__':main()
