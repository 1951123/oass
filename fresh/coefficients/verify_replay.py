"""Offline raw-response/compact-store replay; historical comparison is optional.

No historical implementation imports, database connection, epsilon or selection.
"""
import argparse,collections,hashlib,json,math,time
from pathlib import Path
from common import rows,sha,write,emit
from replay import certify


def rounded(raw):
 # Independent expression of clamp_row_est and default round-to-nearest-even.
 if math.isnan(raw) or raw>1e100:return 1e100
 return 1.0 if raw<=1 else float(round(raw))


def historical_rows(root,identity):
 for chunk in identity['chunks']:
  path=root/'raw'/chunk['raw']
  assert sha(path)==chunk['raw_sha256']
  yield from rows(path)


def verify(run,inputs,out,historical=None):
 started=time.monotonic();counts=collections.Counter();differences=collections.Counter();examples=[]
 identity=json.loads((run/'identity.json').read_text());binding=json.loads((run/'binding.json').read_text());dataset=binding['table']
 assert sha(inputs/(dataset+'-train.jsonl.gz'))==identity['workload_sha256']
 assert sha(inputs/(dataset+'-catalog.json'))==identity['catalog_sha256']
 catalog={c['candidate_id']:c for c in binding['candidates']};queries=iter(rows(inputs/(dataset+'-train.jsonl.gz')))
 history=None;hi=None
 if historical:
  hi=json.loads((historical/'identity-status.json').read_text());assert hi['status']=='complete'
  history=iter(historical_rows(historical,hi))
 out.mkdir(parents=True,exist_ok=True)
 def diff(kind,q,cid,a,b):
  if a!=b:
   differences[kind]+=1
   if len(examples)<20:examples.append({'kind':kind,'query_id':q,'candidate_id':cid,'new':a,'historical':b})
 with (out/'replay-mismatches.jsonl').open('w') as errors:
  for done in sorted(run.glob('chunk-*-done.json')):
   prefix=done.name.removesuffix('-done.json');d=json.loads(done.read_text());rp=run/(prefix+'-raw.jsonl.gz');cp=run/(prefix+'-coefficients.jsonl.gz')
   assert sha(rp)==d['raw_sha256'] and sha(cp)==d['coefficients_sha256']
   observations=iter(rows(rp))
   for compact in rows(cp):
    q=next(queries);qid=q['query_id'];i=counts['occurrences'];assert q['source_index']==i
    assert compact['query_id']==qid and compact['sql_sha256']==q['sql_sha256'] and compact['truth_rows']==q['truth_rows'] and compact['groups']==q['groups']
    assert hashlib.sha256(q['sql'].encode()).hexdigest()==q['sql_sha256']
    assert set(compact['eligibility'])==set(catalog)
    h=next(history) if history else None
    if h:
     assert h['query_id']==qid==hi['binding']['query_ids'][i]
     assert hi['binding']['query_sql_sha256'][i]==q['sql_sha256']
     assert h['truth_rows']==q['truth_rows'] and h['predicate_clause_groups']==q['groups']
     counts['historical_sql_truth_groups_checked']+=1
    baseline=compact['baseline'];base_observation=next(observations)
    assert base_observation['query_id']==qid and base_observation['candidate_id'] is None and base_observation['sql_sha256']==q['sql_sha256']
    b,_=certify(base_observation['response'],binding['relation_oid'])
    assert baseline=={'rel_tuples':b['rel_tuples'],'selectivity':b['selectivity'],'raw_rows':b['nrows_preclamp'],'plan_rows':base_observation['response']['Plan']['Plan Rows']}
    raw=baseline['rel_tuples']*baseline['selectivity'];actual=base_observation['response']['Plan']['Plan Rows']
    counts['baseline_checked']+=1;counts['baseline_raw_zero']+=baseline['raw_rows']==0
    if rounded(raw)!=actual:
     counts['baseline_mismatches']+=1;emit(errors,{'query_id':qid,'candidate_id':None,'raw_prediction':raw,'predicted':rounded(raw),'measured':actual})
    if h:
     hb=next(e for e in h['baseline']['diagnostics']['Events'] if e['type']=='base_estimate')
     for k in ['rel_tuples','selectivity','nrows_preclamp','rows_postclamp']:diff('baseline_'+k,qid,None,b[k],hb[k])
     counts['historical_baseline_checked']+=1
    measured_ids=set()
    for cid,c in sorted(catalog.items()):
     status='endpoint_not_predicated' if not set(c['columns'])<=set(q['groups']) else 'no_materialized_mcv_payload' if not c['payload'] else 'verified_eligible'
     assert compact['eligibility'][cid]==status
     counts[status]+=1
     if h:
      audit=h['candidate_audit'][cid];hs=audit['reason'] if audit['status']=='verified_ineligible' else audit['status'];diff('eligibility',qid,cid,status,hs)
     if status!='verified_eligible':continue
     measured_ids.add(cid);x=compact['singleton'][cid];observation=next(observations)
     assert observation['query_id']==qid and observation['candidate_id']==cid and observation['sql_sha256']==q['sql_sha256']
     expected=sum(len(q['groups'][col]) for col in c['columns'])
     sb,e=certify(observation['response'],binding['relation_oid'],c['oid'],expected)
     assert x=={**{k:e[k] for k in ['simple_sel','stat_sel','mcv_sel','mcv_basesel','mcv_totalsel']},'raw_rows':sb['nrows_preclamp'],'plan_rows':observation['response']['Plan']['Plan Rows'],'claimed_clause_count':expected}
     counts['singleton_checked']+=1;counts['singleton_raw_zero']+=x['raw_rows']==0;counts['singleton_between_groups']+=expected>2
     if x['simple_sel']<=0:
      counts['invalid_denominator']+=1;emit(errors,{'query_id':qid,'candidate_id':cid,'error':'invalid denominator'})
     else:
      residual=baseline['selectivity']/x['simple_sel'];product=1.0*x['stat_sel'];raw=baseline['rel_tuples']*(product*residual);actual=observation['response']['Plan']['Plan Rows']
      if rounded(raw)!=actual:
       counts['singleton_mismatches']+=1;emit(errors,{'query_id':qid,'candidate_id':cid,'raw_prediction':raw,'predicted':rounded(raw),'measured':actual})
     if h:
      old=h['singleton'][cid];he=next(e for e in old['diagnostics']['Events'] if e['type']=='mcv_estimate')
      for k in ['simple_sel','stat_sel','mcv_sel','mcv_basesel','mcv_totalsel','clause_count']:diff('singleton_'+k,qid,cid,e[k],he[k])
      diff('singleton_raw_rows',qid,cid,x['raw_rows'],old['nrows_preclamp']);diff('singleton_plan_rows',qid,cid,x['plan_rows'],old['rows_postclamp']);counts['historical_singleton_checked']+=1
    assert set(compact['singleton'])==measured_ids
    counts['occurrences']+=1
   assert next(observations,None) is None,'extra raw response'
   if counts['occurrences']%10000==0:print(dataset,counts['occurrences'],'checked',round(time.monotonic()-started,1),flush=True)
 assert counts['occurrences']==identity['limit']
 if identity['limit']==100000:assert next(queries,None) is None
 if history:assert next(history,None) is None
 summary=json.loads((run/'summary.json').read_text());assert summary['status']=='COMPLETE'
 assert counts['baseline_checked']==summary['counts']['baseline_calls'] and counts['singleton_checked']==summary['counts']['singleton_calls']
 assert counts['verified_eligible']+counts['endpoint_not_predicated']+counts['no_materialized_mcv_payload']==len(catalog)*counts['occurrences']
 report={'dataset':dataset,'counts':dict(counts),'seconds':time.monotonic()-started,'historical_comparison':'per-occurrence and per-measured-singleton' if history else 'not_requested','historical_identity_sha256':sha(historical/'identity-status.json') if history else None,'historical_differences':dict(differences),'first_differences':examples,'status':'MATCH' if not any(counts[k] for k in ['baseline_mismatches','singleton_mismatches','invalid_denominator']) else 'REPLAY_RESIDUALS'}
 write(out/'verification.json',report);return report

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--inputs',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--historical',type=Path);a=p.parse_args();print(json.dumps(verify(a.run,a.inputs,a.out,a.historical),indent=2))
