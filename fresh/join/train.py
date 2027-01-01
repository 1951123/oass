"""Physical NoExt/singleton acquisition, exact local truth and native replay certification."""
import argparse,collections,resource
import psycopg
from common import *
from replay import certify as certify_response,predict

def truth(c,r,tasks):
 path=r/'runs/train-v1/truth.jsonl';done={x['task_id'] for x in rows(path)} if path.exists() else set()
 with path.open('a') as f:
  for i,q in enumerate(tasks):
   if q['task_id'] in done:continue
   sql=('SELECT COALESCE(sum(n),0) FROM truth.fact_groups' if q['table']=='registration' else 'SELECT count(*) FROM public.'+q['table'])+' WHERE '+q['condition']
   t=time.monotonic();x={'task_id':q['task_id'],'sql':sql}
   try:x.update(truth=int(c.execute(sql).fetchone()[0]),status='ok')
   except psycopg.Error as e:x.update(status='failed',error=str(e),sqlstate=e.sqlstate)
   x['wall_seconds']=time.monotonic()-t;emit(f,x)
   assert x['status']=='ok',x
   if (i+1)%2000==0:print('truth',i+1,len(tasks),flush=True)
 # 12 deterministic tasks per table independently use the actual base table COUNT.
 truths={x['task_id']:x for x in rows(path)};audit=r/'runs/train-v1/truth-audit.jsonl'
 if not audit.exists():
  with audit.open('w') as f:
   for table in COLS:
    qs=sorted([q for q in tasks if q['table']==table],key=lambda q:digest(['count-audit-v1',q['task_id']]))[:12]
    for q in qs:
     sql='SELECT count(*) FROM public.'+table+' WHERE '+q['condition'];t=time.monotonic();v=int(c.execute(sql).fetchone()[0]);x={'task_id':q['task_id'],'sql':sql,'count':v,'expected':truths[q['task_id']]['truth'],'equal':v==truths[q['task_id']]['truth'],'wall_seconds':time.monotonic()-t};emit(f,x);assert x['equal']

def acquire(c,r,tasks):
 catalog=protocol()['candidates'];out=r/'runs/train-v1'
 with (out/'deployments.jsonl').open('a') as df:
  for case in [None,*catalog]:
   label='baseline' if case is None else case['statistic_name'];path=out/(label+'.jsonl')
   applicable=tasks if case is None else [q for q in tasks if q['table']==case['table'] and set(case['columns'])<=set(p['column'] for p in q['predicates'])]
   done={x['task_id'] for x in rows(path)} if path.exists() else set()
   if len(done)==len(applicable):continue
   dep=deploy(c,r,[] if case is None else [case['candidate_id']],label);emit(df,dep)
   has_payload=case is None or dep['objects'][0]['payload_sha256'] is not None
   with path.open('a') as f:
    for i,q in enumerate(applicable):
     if q['task_id'] in done:continue
     x={'task_id':q['task_id'],'candidate_id':None if case is None else case['candidate_id'],'deployment_sha256':digest(dep)};t=time.monotonic()
     if not has_payload:x.update(status='no_mcv_payload')
     else:
      try:x.update(status='ok',response=c.execute('EXPLAIN (ESS_DIAGNOSTICS, FORMAT JSON) '+q['sql']).fetchone()[0])
      except psycopg.Error as e:x.update(status='failed',error=str(e),sqlstate=e.sqlstate)
     x['wall_seconds']=time.monotonic()-t;emit(f,x);assert x['status']!='failed',x
     if (i+1)%5000==0:print('coefficients',label,i+1,len(applicable),flush=True)
   print('completed',label,len(applicable),'payload',has_payload,flush=True)

def certify(r,tasks):
 out=r/'runs/train-v1';cat=protocol()['candidates'];env=json.loads((r/'runs/environment.json').read_text());oids={x['relname']:int(x['oid']) for x in env['relations'] if x['relkind']=='r'}
 truths={x['task_id']:x['truth'] for x in rows(out/'truth.jsonl')};baseline={x['task_id']:x for x in rows(out/'baseline.jsonl')}
 singles={x['candidate_id']:{z['task_id']:z for z in rows(out/(x['statistic_name']+'.jsonl'))} for x in cat}
 deps={x['arm']:x for x in rows(out/'deployments.jsonl')};counts=collections.Counter();failures=[]
 with gzip.open(out/'certified.jsonl.gz','wt') as f:
  for q in tasks:
   tid=q['task_id'];b,_=certify_response(baseline[tid]['response'][0],oids[q['table']]);est={};eligible=[];states={}
   assert predict(b,[])[1]==b['rows_postclamp']
   for cand in cat:
    cid=cand['candidate_id']
    if cand['table']!=q['table'] or not set(cand['columns'])<=set(q['groups']):states[cid]='endpoint_not_predicated';continue
    raw=singles[cid][tid]
    if raw['status']=='no_mcv_payload':states[cid]='no_materialized_mcv_payload';continue
    obj=deps[cand['statistic_name']]['objects'][0];n=sum(len(q['groups'][col]) for col in cand['columns'])
    try:sb,e=certify_response(raw['response'][0],oids[q['table']],int(obj['oid']),n)
    except Exception as error:
     write_json(out/'certification-failure.json',{'task_id':tid,'candidate':cid,'error':str(error),'response':raw['response']});raise
    assert sb['rel_tuples']==b['rel_tuples']
    states[cid]='verified_eligible';eligible.append(cid);est[cid]={**e,'raw_rows':sb['nrows_preclamp'],'rows_postclamp':sb['rows_postclamp']}
    if predict(b,[e])[1]!=sb['rows_postclamp']:failures.append({'task_id':tid,'candidate':cid,'predicted':predict(b,[e])[1],'actual':sb['rows_postclamp']})
   counts.update(states.values());counts['unique_tasks']+=1;counts['occurrences']+=q['multiplicity'];counts['baseline_raw_zero']+=b['nrows_preclamp']==0;counts['singleton_raw_zero']+=sum(x['raw_rows']==0 for x in est.values())
   emit(f,{'query_id':tid,'table':q['table'],'multiplicity':q['multiplicity'],'truth_rows':truths[tid],'baseline':b,'singleton':est,'eligible_candidate_ids':sorted(eligible),'eligibility':states})
 write_json(out/'certification.json',{'counts':dict(counts),'singleton_replay_mismatches':failures,'mismatch_count':len(failures)})
 print('certified',dict(counts),'residuals',len(failures),flush=True)

def main():
 p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);p.add_argument('--stage',choices=['collect','certify'],default='collect');a=p.parse_args();r=a.runtime;tasks=list(rows(ROOT/'evidence/train-tasks.jsonl.gz'));start=time.monotonic()
 write_json(r/'runs/train-v1'/('session-'+str(time.time_ns())+'.json'),{'started_unix':time.time(),'stage':a.stage,'source_commit':os.popen('git rev-parse HEAD').read().strip(),'source_files':{f.name:sha(f) for f in ROOT.glob('*.py')}})
 if a.stage=='collect':
  with psycopg.connect(os.environ['ESS_DATABASE_DSN'],autocommit=True) as c:
   configure(c)
   for label,fn in [('truth',truth),('coefficient_acquisition',acquire)]:
    phase=time.monotonic();fn(c,r,tasks)
    write_json(r/'runs/train-v1'/(label+'-resources.json'),{'wall_seconds':time.monotonic()-phase,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
 certify(r,tasks)
 write_json(r/'runs/train-v1/resources.json',{'wall_seconds':time.monotonic()-start,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'research_commit':os.popen('git rev-parse HEAD').read().strip()})
if __name__=='__main__':main()
