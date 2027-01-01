"""Resumable dataset-local Test acquisition; raw responses precede certification."""
import argparse,collections,gzip,json,os,resource,subprocess,time
from pathlib import Path
import psycopg
from binding import bind
from common import ROOT,digest,sha,write,rows,emit
from replay import certify,predict

def run(dsn,dataset,inputs,s1_run,out,chunk_size=1000,limit=10000):
 started=time.monotonic();out.mkdir(parents=True,exist_ok=True);mismatches=(out/'replay-mismatches.jsonl').open('a')
 source_sha=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
 catalog=json.loads((inputs/(dataset+'-catalog.json')).read_text());prepared=json.loads((s1_run/'database/preparation.json').read_text())
 source={'workload_sha256':sha(inputs/(dataset+'-test.jsonl.gz')),'catalog_sha256':sha(inputs/(dataset+'-catalog.json')),'source_sha':source_sha,'limit':limit,'chunk_size':chunk_size}
 with psycopg.connect(dsn,autocommit=True) as c:
  binding=bind(c,dataset,catalog,prepared);identity={**source,'binding_sha256':digest(binding)}
  if (out/'identity.json').exists():assert json.loads((out/'identity.json').read_text())==identity,'run identity drift'
  else:write(out/'identity.json',identity);write(out/'binding.json',binding)
  candidates=binding['candidates'];relid=binding['relation_oid'];totals=collections.Counter();completed=0;raw=None;compact=None;report={}
  for q in rows(inputs/(dataset+'-test.jsonl.gz')):
   index=q['source_index']
   if index>=limit:break
   number=index//chunk_size;prefix=f'chunk-{number:04d}';done=out/(prefix+'-done.json')
   if index%chunk_size==0:
    if done.exists():
     d=json.loads(done.read_text());assert sha(out/(prefix+'-raw.jsonl.gz'))==d['raw_sha256'] and sha(out/(prefix+'-coefficients.jsonl.gz'))==d['coefficients_sha256'];totals.update(d['counts']);completed+=d['counts']['occurrences'];print(dataset,'reuse',completed,flush=True)
    else:
     assert not (out/(prefix+'-raw.partial.gz')).exists(),'incomplete chunk preserved: inspect failure before retry'
     raw=gzip.open(out/(prefix+'-raw.partial.gz'),'wt',compresslevel=1);compact=gzip.open(out/(prefix+'-coefficients.partial.gz'),'wt',compresslevel=1);chunk_counts=collections.Counter();chunk_started=time.monotonic()
   if done.exists():continue
   active_candidate=None
   record={'query_id':q['query_id'],'sql_sha256':q['sql_sha256'],'truth_rows':q['truth_rows'],'groups':q['groups'],'baseline':None,'singleton':{},'eligibility':{}}
   def observe(oid,cid,expected=0):
    nonlocal active_candidate
    active_candidate=cid
    value='' if oid is None else str(oid)
    c.execute("SELECT set_config('ess.whatif_stats_subset',%s,false),set_config('ess.whatif_stats_priority',%s,false)",(value,value))
    document=c.execute('EXPLAIN (ESS_DIAGNOSTICS, FORMAT JSON) '+q['sql']).fetchone()[0][0]
    # Preserve response before any consumer checks; no raw plan reconstructed.
    emit(raw,{'query_id':q['query_id'],'sql_sha256':q['sql_sha256'],'candidate_id':cid,'response':document})
    chunk_counts['baseline_calls' if cid is None else 'singleton_calls']+=1
    b,e=certify(document,relid,oid,expected)
    if b['nrows_preclamp']==0:chunk_counts['baseline_raw_zero' if cid is None else 'singleton_raw_zero']+=1
    return b,e,document['Plan']['Plan Rows']
   try:
    b,_,measured=observe(None,None);record['baseline']={'rel_tuples':b['rel_tuples'],'selectivity':b['selectivity'],'raw_rows':b['nrows_preclamp'],'plan_rows':measured}
    predicted_raw,predicted=predict(b,[])
    if predicted!=measured:chunk_counts['baseline_replay_mismatch']+=1;emit(mismatches,{'query_id':q['query_id'],'candidate_id':None,'predicted':predicted,'actual':measured})
    for cand in candidates:
     cid=cand['candidate_id'];cols=cand['columns']
     if not set(cols)<=set(q['groups']):record['eligibility'][cid]='endpoint_not_predicated';chunk_counts['endpoint_not_predicated']+=1;continue
     if not cand['payload']:record['eligibility'][cid]='no_materialized_mcv_payload';chunk_counts['no_materialized_mcv_payload']+=1;continue
     expected=sum(len(q['groups'][col]) for col in cols)
     sb,e,measured=observe(cand['oid'],cid,expected);record['eligibility'][cid]='verified_eligible';chunk_counts['verified_eligible']+=1
     record['singleton'][cid]={'simple_sel':e['simple_sel'],'stat_sel':e['stat_sel'],'mcv_sel':e['mcv_sel'],'mcv_basesel':e['mcv_basesel'],'mcv_totalsel':e['mcv_totalsel'],'raw_rows':sb['nrows_preclamp'],'plan_rows':measured,'claimed_clause_count':e['clause_count']}
     try:predicted_raw,predicted=predict(b,[e])
     except ValueError as error:
      chunk_counts['invalid_denominator']+=1;emit(mismatches,{'query_id':q['query_id'],'candidate_id':cid,'error':str(error)});continue
     if predicted!=measured:chunk_counts['singleton_replay_mismatch']+=1;emit(mismatches,{'query_id':q['query_id'],'candidate_id':cid,'predicted_raw':predicted_raw,'predicted':predicted,'actual':measured})
    emit(compact,record);chunk_counts['occurrences']+=1
   except Exception as exc:
    raw.close();compact.close();write(out/(prefix+'-failure.json'),{'query_id':q['query_id'],'candidate_id':active_candidate,'status':'invalid_diagnostic_or_execution_failure','error_type':type(exc).__name__,'error':str(exc),'counts':dict(chunk_counts)});raise
   if (index+1)%chunk_size==0 or index+1==limit:
    raw.close();compact.close()
    rp=out/(prefix+'-raw.jsonl.gz');cp=out/(prefix+'-coefficients.jsonl.gz');os.replace(out/(prefix+'-raw.partial.gz'),rp);os.replace(out/(prefix+'-coefficients.partial.gz'),cp)
    d={'counts':dict(chunk_counts),'seconds':time.monotonic()-chunk_started,'raw_sha256':sha(rp),'coefficients_sha256':sha(cp),'bytes':rp.stat().st_size+cp.stat().st_size};write(done,d);totals.update(chunk_counts);completed+=chunk_counts['occurrences']
    report={'dataset':dataset,'status':'RUNNING','counts':dict(totals),'completed_occurrences':completed,'session_seconds':time.monotonic()-started,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss};write(out/'summary.json',report);print(dataset,completed,dict(totals),'seconds',round(report['session_seconds'],1),flush=True)
  assert completed==limit
  usage=resource.getrusage(resource.RUSAGE_SELF)
  report={'dataset':dataset,'status':'COMPLETE','counts':dict(totals),'completed_occurrences':completed,'session_seconds':time.monotonic()-started,'acquisition_chunk_seconds':sum(json.loads(p.read_text())['seconds'] for p in out.glob('chunk-*-done.json')),'peak_rss_kib':usage.ru_maxrss,'client_cpu_seconds':usage.ru_utime+usage.ru_stime,'artifact_bytes':sum(p.stat().st_size for p in out.iterdir() if p.is_file())};write(out/'summary.json',report)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--dsn',required=True);p.add_argument('--dataset',required=True);p.add_argument('--inputs',type=Path,required=True);p.add_argument('--s1-run',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--chunk-size',type=int,default=1000);p.add_argument('--limit',type=int,default=10000)
 a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
 with (a.out/'replay-mismatches.jsonl').open('a') as mismatches:run(a.dsn,a.dataset,a.inputs,a.s1_run,a.out,a.chunk_size,a.limit)
