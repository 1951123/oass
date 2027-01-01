"""Bounded synthetic diagnostics: competing/disjoint groups and raw zero."""
import argparse,json
from pathlib import Path
import psycopg
from common import write
from replay import certify,matching,predict


def run(dsn,out):
 records=[]
 with psycopg.connect(dsn,autocommit=True) as c:
  c.execute('SET max_parallel_workers_per_gather=0; SET max_parallel_workers=0; SET ess.whatif_stats_enabled=on')
  c.execute('CREATE TEMP TABLE s2_fixture (a int,b int,c int,d int)')
  c.execute('INSERT INTO s2_fixture SELECT i%2,i%2,i%2,i%2 FROM generate_series(1,1000)i')
  cols={'ab':['a','b'],'bc':['b','c'],'cd':['c','d']}
  for name,columns in cols.items():c.execute('CREATE STATISTICS s2_'+name+' (mcv) ON '+','.join(columns)+' FROM s2_fixture')
  c.execute('ANALYZE s2_fixture')
  relid=c.execute("SELECT 's2_fixture'::regclass::oid").fetchone()[0]
  oids={name.removeprefix('s2_'):oid for name,oid in c.execute('SELECT stxname,oid FROM pg_statistic_ext WHERE stxrelid=%s',(relid,))};inverse={v:k for k,v in oids.items()}
  def observe(sql,order):
   ids=','.join(str(oids[k]) for k in order);c.execute("SELECT set_config('ess.whatif_stats_subset',%s,false),set_config('ess.whatif_stats_priority',%s,false)",(ids,ids))
   return c.execute('EXPLAIN (ESS_DIAGNOSTICS, FORMAT JSON) '+sql).fetchone()[0][0]
  cases=[('between','SELECT * FROM s2_fixture WHERE a BETWEEN 0 AND 1 AND b=0 AND c=0 AND d=0',{'a':2,'b':1,'c':1,'d':1}),('zero','SELECT * FROM s2_fixture WHERE a=0 AND b=1 AND c=1 AND d=1',{'a':1,'b':1,'c':1,'d':1})]
  for label,sql,groups in cases:
   base_doc=observe(sql,[]);b,_=certify(base_doc,relid);single={};single_docs={}
   for cid,columns in cols.items():
    doc=observe(sql,[cid]);_,e=certify(doc,relid,oids[cid],sum(groups[x] for x in columns));single[cid]=e;single_docs[cid]=doc
   for order in [['ab','bc','cd'],['bc','ab','cd']]:
    actual=observe(sql,order);events=actual['ESS Diagnostics']['Events'];accepted=matching(order,set(cols),cols);observed=[inverse[e['stat_oid']] for e in events if e['type']=='mcv_selection']
    assert set(accepted)==set(observed)
    raw,plan=predict(b,[single[k] for k in sorted(accepted)])
    assert plan==actual['Plan']['Plan Rows']
    for e in events:
     if e['type']=='mcv_estimate':assert e['clause_count']==sum(groups[x] for x in cols[inverse[e['stat_oid']]])
    records.append({'case':label,'sql':sql,'order':order,'accepted':accepted,'actual_mcv_order':observed,'predicted_raw':raw,'predicted_rows':plan,'baseline':base_doc,'singletons':single_docs,'actual':actual})
  write(out,{'cases':records,'passed':len(records),'scope':'synthetic fixture only; temporary table dropped on disconnect'})
  assert any(r['predicted_raw']==0 for r in records)
 return records

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--dsn',required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.dsn,a.out)
