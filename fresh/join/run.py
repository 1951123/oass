"""Single-client census and bounded, balanced timing. No result cache."""
import argparse,resource,random,collections
import psycopg
from common import *

def observe(c,q,arm):
 t=time.monotonic();x={'query_id':q['query_id'],'arm':arm,'sql_sha256':q['sql_sha256']}
 try:
  raw=c.execute('EXPLAIN (VERBOSE, ESS_DIAGNOSTICS, FORMAT JSON) '+q['sql']).fetchone()[0]
  x.update(status='ok',response=raw,physical_sha256=digest(physical(raw[0]['Plan'])))
 except psycopg.Error as e:x.update(status='failed',sqlstate=e.sqlstate,error=str(e))
 x['wall_seconds']=time.monotonic()-t;return x

def census(c,r):
 start=time.monotonic();ws=workload();out=r/'runs';p=protocol()
 write_json(out/'natural-environment.json',{'settings':settings(c),'relations':relations(c),'ordinary_statistics_sha256':digest(ordinary(c)),'research_commit':os.popen('git rev-parse HEAD').read().strip(),'protocol_sha256':sha(ROOT/'protocol.json')})
 with (out/'deployments.jsonl').open('a') as df:
  for arm in p['orders']:
   path=out/f'natural-{arm}.jsonl';done={x['query_id'] for x in rows(path)} if path.exists() else set()
   if len(done)==10000:continue
   ctx=deploy(c,r,protocol()['orders'][arm],arm);emit(df,ctx)
   with path.open('a') as f:
    for i,q in enumerate(ws):
     if q['query_id'] in done:continue
     x=observe(c,q,arm);x['deployment_sha256']=digest(ctx);emit(f,x)
     if (i+1)%1000==0:print('census',arm,i+1,round(time.monotonic()-start,1),flush=True)
   assert digest(ordinary(c))==ctx['ordinary_statistics_sha256']
 write_json(out/'natural-resources.json',{'wall_seconds':time.monotonic()-start,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})

def timing(c,r):
 out=r/'runs';p=protocol();ws={q['query_id']:q for q in workload()};ids={x['query_id'] for x in p['timing']['sample']}
 frozen={}
 for arm in p['orders']:
  for x in rows(out/f'natural-{arm}.jsonl'):
   if x['query_id'] in ids:frozen[x['query_id'],arm]=x
 assert len(frozen)==512*13
 # Retain the original start across resume, never reset the wall-clock budget.
 state=out/'timing-state.json'
 if not state.exists():write_json(state,{'started_unix':time.time(),'research_commit':os.popen('git rev-parse HEAD').read().strip(),'protocol_sha256':sha(ROOT/'protocol.json')})
 started=json.loads(state.read_text())['started_unix'];limit=p['timing']['wall_limit_seconds']
 def remaining():return limit-(time.time()-started)
 path=out/'timing-events.jsonl';past=list(rows(path)) if path.exists() else [];done={(x['query_id'],x['arm'],x['phase']) for x in past}
 warmed={(x['query_id'],x['arm']) for x in past if x['phase']==0 and x.get('truth_equal')}
 count=len(past);errors=0;begin=time.monotonic()
 with path.open('a') as f,(out/'timing-deployments.jsonl').open('a') as df:
  for batch in p['timing']['batches']:
   for phase,arms in enumerate(batch['arm_orders']):
    for arm in arms:
     pending=[qid for qid in batch['query_ids'] if (qid,arm,phase) not in done]
     if not pending:continue
     dep=None
     if remaining()>0:
      c.execute("SELECT set_config('statement_timeout',%s,false)",(str(max(1,min(60000,int(remaining()*1000)))),))
      dep=deploy(c,r,protocol()['orders'][arm],arm);emit(df,{'batch':batch['batch'],'phase':phase,**dep})
     for qid in pending:
      q=ws[qid];x={'query_id':qid,'arm':arm,'phase':phase,'batch':batch['batch'],'kind':'warmup' if phase==0 else 'timing','utc_unix':time.time()}
      prior=frozen[qid,arm]
      if remaining()<=0:x['status']='not_started_wall_limit'
      elif prior['status']!='ok':x['status']='natural_plan_unavailable'
      elif phase>0 and (qid,arm) not in warmed:x['status']='warmup_not_certified'
      else:
       c.execute("SELECT set_config('statement_timeout',%s,false)",(str(max(1,min(60000,int(remaining()*1000)))),))
       t=time.monotonic()
       try:
        if phase==0:
         value=c.execute(q['sql']).fetchone()[0];x.update(status='ok' if value==q['truth'] else 'truth_mismatch',count=value,truth_equal=value==q['truth'])
         if x['truth_equal']:warmed.add((qid,arm))
        else:
         raw=c.execute('EXPLAIN (ANALYZE, VERBOSE, TIMING OFF, SUMMARY ON, FORMAT JSON) '+q['sql']).fetchone()[0]
         equal=same_plan(prior['response'][0]['Plan'],raw[0]['Plan'])
         x.update(status='ok' if equal else 'plan_drift',response=raw,execution_ms=raw[0]['Execution Time'],planning_ms=raw[0]['Planning Time'],same_as_frozen=equal)
       except psycopg.Error as e:x.update(status='timeout' if e.sqlstate=='57014' else 'failed',sqlstate=e.sqlstate,error=str(e))
       x['wall_seconds']=time.monotonic()-t
      emit(f,x);done.add((qid,arm,phase));count+=1;errors+=x['status']!='ok'
      if x['status']=='truth_mismatch':raise RuntimeError('Warmup truth mismatch: evidence saved; stop for diagnosis')
     os.fsync(f.fileno())
     print('timing',batch['batch'],phase,arm,'events',count,'errors',errors,'elapsed',round(time.time()-started,1),flush=True)
 write_json(out/'timing-resources.json',{'wall_seconds':time.time()-started,'current_process_wall_seconds':time.monotonic()-begin,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'events':len(done),'remaining_seconds':remaining()})

def stratified_sample(changed,ids,p):
 groups={'changed':[q for q in ids if q in changed],'unchanged':[q for q in ids if q not in changed]}
 sizes={'changed':min(128,len(groups['changed'])),'unchanged':min(384,len(groups['unchanged']))}
 missing=512-sum(sizes.values())
 for h in ['changed','unchanged']:
  add=min(missing,len(groups[h])-sizes[h]);sizes[h]+=add;missing-=add
 assert not missing
 sample=[]
 for h,qs in groups.items():
  n=sizes[h]
  for q in sorted(qs,key={q:i for i,q in enumerate(p['sample_ranks'])}.__getitem__)[:n]:sample.append({'query_id':q,'stratum':h,'N_h':len(qs),'n_h':n,'weight':len(qs)/n})
 return sample

def freeze_sample(r):
 p=protocol();assert len(p['orders'])==13
 by=collections.defaultdict(set)
 for arm in p['orders']:
  count=0
  for x in rows(r/'runs'/('natural-'+arm+'.jsonl')):
   assert x['status']=='ok',x
   by[x['query_id']].add(x['physical_sha256']);count+=1
  assert count==10000
 assert len(by)==10000
 sample=stratified_sample({q for q,v in by.items() if len(v)>1},sorted(by),p)
 order=[x['query_id'] for x in sample];random.Random(p['schedule_seed']).shuffle(order);arms=list(p['orders']);batches=[]
 for i in range(0,512,13):
  b=i//13;phases=[]
  for phase in range(4):
   seq=arms if phase%2==0 else arms[::-1];shift=(b+3*phase)%13;phases.append(seq[shift:]+seq[:shift])
  batches.append({'batch':b,'query_ids':order[i:i+13],'arm_orders':phases})
 p['timing'].update(sample=sample,batches=batches);write_json(ROOT/'protocol.json',p)
 write_json(ROOT/'evidence/sample-freeze.json',{'any_arm_changes':sum(len(v)>1 for v in by.values()),'occurrences':10000,'sample_size':512,'strata':{h:{'N':next((x['N_h'] for x in sample if x['stratum']==h),0),'n':sum(x['stratum']==h for x in sample)} for h in ['changed','unchanged']},'protocol_sha256':sha(ROOT/'protocol.json'),'natural_files':{a:sha(r/'runs'/('natural-'+a+'.jsonl')) for a in p['orders']}})
 print((ROOT/'evidence/sample-freeze.json').read_text())

def test_truth(c,r):
 oldtruth={x['task_id']:x for x in rows(r/'runs/train-v1/truth.jsonl')}
 path=r/'runs/test-local-truth.jsonl';done={x['task_id'] for x in rows(path)} if path.exists() else set()
 with path.open('a') as f:
  for q in workload():
   for table in COLS:
    cond=' AND '.join(q['predicate_groups'][table]) or 'TRUE';sql='SELECT * FROM public.'+table+' WHERE '+cond+';';tid=table+':'+hashlib.sha256(sql.encode()).hexdigest()
    if tid in done:continue
    x={'task_id':tid,'table':table,'condition':cond}
    if tid in oldtruth:x.update(truth=oldtruth[tid]['truth'],source='same-snapshot-Train-local-COUNT',wall_seconds=0)
    else:
     count_sql=('SELECT COALESCE(sum(n),0) FROM truth.fact_groups' if table=='registration' else 'SELECT count(*) FROM public.'+table)+' WHERE '+cond;t=time.monotonic()
     x.update(truth=int(c.execute(count_sql).fetchone()[0]),source='new-local-COUNT',sql=count_sql,wall_seconds=time.monotonic()-t)
    emit(f,x);done.add(tid)
 print('Test local truth scopes',len(done),flush=True)

def main():
 parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['census','freeze-sample','timing','test-truth']);parser.add_argument('--runtime',type=Path,required=True);a=parser.parse_args()
 if a.stage=='freeze-sample':freeze_sample(a.runtime);return
 with psycopg.connect(os.environ['ESS_DATABASE_DSN'],autocommit=True) as c:
  configure(c)
  if a.stage=='test-truth':test_truth(c,a.runtime)
  else:
   {'census':census,'timing':timing}[a.stage](c,a.runtime)
   env=json.loads((a.runtime/'runs/environment.json').read_text())
   result={'stage':a.stage,'relations':relations(c),'ordinary_statistics_sha256':digest(ordinary(c)),'settings':settings(c),'completed_unix':time.time()}
   result['relations_unchanged']=result['relations']==env['relations'];result['ordinary_unchanged']=result['ordinary_statistics_sha256']==env['ordinary_statistics_sha256']
   write_json(a.runtime/'runs'/(a.stage+'-end-context.json'),result)
   assert result['relations_unchanged'] and result['ordinary_unchanged']
if __name__=='__main__':main()
