"""Train-only composition audit using this run's physical deployment and coefficients."""
import argparse,collections
import psycopg
from common import *
from replay import matching,predict

def main():
 p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);a=p.parse_args();r=a.runtime;ps=protocol()
 tasks=list(rows(ROOT/'evidence/train-tasks.jsonl.gz'));chosen=[]
 for table in COLS:chosen.extend(sorted((q for q in tasks if q['table']==table),key=lambda q:digest(['native-check-v1',q['task_id']]))[:12])
 ids={q['task_id'] for q in chosen};raw={x['query_id']:x for x in rows(r/'runs/train-v1/certified.jsonl.gz') if x['query_id'] in ids}
 endpoints={x['candidate_id']:tuple(x['table']+'.'+col for col in x['columns']) for x in ps['candidates']};result=[]
 with psycopg.connect(os.environ['ESS_DATABASE_DSN'],autocommit=True) as c:
  configure(c)
  for arm in ['NoExt','A','B','C','D']:
   order=ps['orders'][arm];dep=deploy(c,r,order,arm);byoid={int(x['oid']):x['candidate_id'] for x in dep['objects']}
   for q in chosen:
    rec=raw[q['task_id']];accepted=matching(order,rec['eligible_candidate_ids'],endpoints);pred=predict(rec['baseline'],[rec['singleton'][x] for x in sorted(accepted)])
    resp=c.execute('EXPLAIN (ESS_DIAGNOSTICS, FORMAT JSON) '+q['sql']).fetchone()[0];events=resp[0]['ESS Diagnostics']['Events'];base=[e for e in events if e['type']=='base_estimate'];assert len(base)==1
    used=sorted(byoid[int(e['stat_oid'])] for e in events if e['type']=='mcv_selection');claims=[e for e in events if e['type']=='mcv_clause']
    result.append({'task_id':q['task_id'],'arm':arm,'predicted_matching':sorted(accepted),'actual_matching':used,'matching_equal':sorted(accepted)==used,'predicted_rows':pred[1],'actual_rows':base[0]['rows_postclamp'],'rows_equal':pred[1]==base[0]['rows_postclamp'],'predicted_preclamp':pred[0],'actual_preclamp':base[0]['nrows_preclamp'],'response':resp,'deployment':dep})
 with gzip.open(ROOT/'evidence/train-native-check.jsonl.gz','wt') as f:
  for x in result:emit(f,x)
 summary={'observations':len(result),'matching_equal':sum(x['matching_equal'] for x in result),'rows_equal':sum(x['rows_equal'] for x in result),'matching_ge2':sum(len(x['actual_matching'])>=2 for x in result)}
 write_json(ROOT/'evidence/train-native-check-summary.json',summary);print(summary)
 assert all(x['matching_equal'] for x in result),'Observed model correspondence mismatch retained'
if __name__=='__main__':main()
