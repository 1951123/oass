"""Small real-PG integration check. Explicit DSN; never starts a formal workload."""
import argparse,importlib.util,json,sys,time,resource
from pathlib import Path
import numpy as np
import psycopg
ROOT=Path(__file__).resolve().parent

def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m

def run(dsn,out):
 out.mkdir(parents=True,exist_ok=True);start=time.monotonic()
 sys.path.insert(0,str(ROOT/'fresh/prepare'))
 interfaces=module('interfaces',ROOT/'fresh/prepare/check_interfaces.py');interfaces.run(dsn,out/'interfaces')
 sys.path.insert(0,str(ROOT/'fresh/coefficients'))
 fixtures=module('fixtures',ROOT/'fresh/coefficients/check_fixtures.py');records=fixtures.run(dsn,out/'replay.json')
 # Populate the same optimizer Data arrays from real fixture diagnostics.
 sys.path.insert(0,str(ROOT/'fresh/selection'))
 from data import Data
 from selection import Stage2Scorer,run_objective_method,full_permutation_extrema
 from graphs import iter_maximal_matchings
 cases=list({r['case']:r for r in records}.values());d=Data.__new__(Data);d.dataset='synthetic'
 d.ids=('ab','bc','cd');d.index={v:i for i,v in enumerate(d.ids)};d.endpoints={'ab':('a','b'),'bc':('b','c'),'cd':('c','d')};d.endpoint_indices=[(0,1),(1,2),(2,3)]
 # The synthetic fixture is exactly a=b=c=d=i%2 for i=1..1000.
 d.truth=np.array([500 if r['case']=='between' else 0 for r in cases]);d.eligible=np.ones((len(cases),3),bool)
 bases=[r['baseline']['ESS Diagnostics']['Events'][0] for r in cases]
 d.base_sel=np.array([b['selectivity'] for b in bases]);d.rel_tuples=np.array([b['rel_tuples'] for b in bases]);d.baseline_raw=np.array([b['nrows_preclamp'] for b in bases])
 d.simple=np.empty((len(cases),3));d.stat=np.empty_like(d.simple)
 for i,r in enumerate(cases):
  for j,c in enumerate(d.ids):
   e=next(e for e in r['singletons'][c]['ESS Diagnostics']['Events'] if e['type']=='mcv_estimate');d.simple[i,j]=e['simple_sel'];d.stat[i,j]=e['stat_sel']
 selected={m:run_objective_method(d,m) for m in ('nominal','global_min','local_max')}
 scorer=Stage2Scorer(d,iter_maximal_matchings);reference=full_permutation_extrema(d,scorer,list(d.ids))
 result={'scope':'synthetic, not an official workload or Full acceptance','fixture_replay_cases':len(records),'selection':selected,'permutation_reference':reference,'join_orders':[]}
 join=module('smoke_join_common',ROOT/'fresh/join/common.py')
 with psycopg.connect(dsn,autocommit=True) as c:
  c.execute('SET max_parallel_workers_per_gather=0; SET max_parallel_workers=0; SET ess.whatif_stats_enabled=off; SET statement_timeout=60000')
  c.execute('CREATE TABLE smoke_geo (id int PRIMARY KEY,x int); CREATE TABLE smoke_status (id int PRIMARY KEY,y int); CREATE TABLE smoke_fact (a int,b int,c int,geo_id int REFERENCES smoke_geo,status_id int REFERENCES smoke_status)')
  try:
   c.execute('INSERT INTO smoke_geo SELECT i,i%2 FROM generate_series(1,10)i; INSERT INTO smoke_status SELECT i,i%3 FROM generate_series(1,6)i; INSERT INTO smoke_fact SELECT i%10,i%10,i%3,1+i%10,1+i%6 FROM generate_series(1,1200)i')
   c.execute('ANALYZE smoke_geo; ANALYZE smoke_status')
   sample=out/'join-sample.bin';c.execute("SELECT set_config('ess.analyze_sample_logical_context','oass-smoke',false),set_config('ess.analyze_sample_logical_export',%s,false)",(str(sample),));c.execute('ANALYZE smoke_fact; RESET ess.analyze_sample_logical_export')
   c.execute("SELECT set_config('ess.analyze_sample_logical_import',%s,false)",(str(sample),))
   q='SELECT count(*) FROM smoke_fact f JOIN smoke_geo g ON g.id=f.geo_id JOIN smoke_status s ON s.id=f.status_id WHERE f.a BETWEEN 2 AND 4 AND f.b=3 AND f.c=1 AND g.x=1 AND s.y=1'
   truth=int(c.execute(q).fetchone()[0]);payloads=None
   for order in [('smoke_ab','smoke_bc'),('smoke_bc','smoke_ab')]:
    c.execute('DROP STATISTICS IF EXISTS smoke_ab,smoke_bc')
    for name in order:c.execute('CREATE STATISTICS '+name+' (mcv) ON '+('a,b' if name=='smoke_ab' else 'b,c')+' FROM smoke_fact')
    c.execute('ANALYZE smoke_fact')
    objects=c.execute("SELECT e.stxname,e.oid,d.stxdmcv::text FROM pg_statistic_ext e JOIN pg_statistic_ext_data d ON d.stxoid=e.oid WHERE e.stxrelid='smoke_fact'::regclass ORDER BY e.oid").fetchall()
    assert [r[0] for r in objects]==list(order)
    values={r[0]:r[2] for r in objects};assert all(values.values())
    if payloads is not None:assert payloads==values
    payloads=values
    natural=c.execute('EXPLAIN (ESS_DIAGNOSTICS, FORMAT JSON) '+q).fetchone()[0][0]
    assert int(c.execute(q).fetchone()[0])==truth
    timed=[]
    for _ in range(3):
     response=c.execute('EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) '+q).fetchone()[0][0]
     (out/f'join-{order[0]}-{len(timed)}.json').write_text(json.dumps({'natural':natural,'executed':response},indent=2)+'\n')
     assert join.same_plan(natural['Plan'],response['Plan']);timed.append(response)
    result['join_orders'].append({'order':order,'oids':[r[1] for r in objects],'payload_hashes':{k:join.digest(v) for k,v in values.items()},'truth':truth,'natural':natural,'timed':timed})
  finally:
   c.execute('RESET ess.analyze_sample_logical_import; RESET ess.analyze_sample_logical_context; DROP TABLE smoke_fact,smoke_geo,smoke_status CASCADE')
 result.update(status='PASS',wall_seconds=time.monotonic()-start,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
 (out/'summary.json').write_text(json.dumps(result,indent=2,default=str)+'\n');print('Smoke PASS: real sample, diagnostics/replay, selection, OIDs/payloads and paired three-table executions.')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--dsn',required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.dsn,a.out.resolve())
