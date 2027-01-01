"""Small synthetic PostgreSQL regression: visibility/order/diagnostics/sample I/O."""
import argparse,json,time
from pathlib import Path
import psycopg
from prepare import snapshot
from restore import write,sha

def run(dsn,out):
 start=time.monotonic();out.mkdir(exist_ok=True,parents=True);result={}
 with psycopg.connect(dsn,autocommit=True) as c:
  result['default_gucs']={k:c.execute('SELECT current_setting(%s)',(k,)).fetchone()[0] for k in ['ess.whatif_stats_enabled','ess.whatif_stats_trace','ess.whatif_stats_subset','ess.whatif_stats_priority','ess.analyze_sample_logical_import','ess.analyze_sample_logical_export']}
  assert result['default_gucs']=={'ess.whatif_stats_enabled':'off','ess.whatif_stats_trace':'off','ess.whatif_stats_subset':'','ess.whatif_stats_priority':'','ess.analyze_sample_logical_import':'','ess.analyze_sample_logical_export':''}
  c.execute('CREATE TABLE s1_fixture (a integer,b integer,c integer,s text)')
  c.execute("INSERT INTO s1_fixture SELECT i%10,i%10,i%3,CASE WHEN i%3=0 THEN NULL ELSE 'x ' END FROM generate_series(1,1200)i")
  c.execute("SELECT set_config('ess.analyze_sample_logical_context','s1-synthetic',false),set_config('ess.analyze_sample_logical_export',%s,false)",(str(out/'fixture.bin'),))
  c.execute('ANALYZE s1_fixture');c.execute('RESET ess.analyze_sample_logical_export')
  original=snapshot(c,'s1_fixture')['ordinary']
  c.execute("SELECT set_config('ess.analyze_sample_logical_import',%s,false)",(str(out/'fixture.bin'),));c.execute('ANALYZE s1_fixture');assert original==snapshot(c,'s1_fixture')['ordinary']
  result['sample_export_import_ordinary_equal']=True;result['synthetic_sample_sha256']=sha(out/'fixture.bin')
  query='SELECT * FROM s1_fixture WHERE a BETWEEN 2 AND 4 AND b=3 AND c=1'
  def explain(diag=True):return c.execute('EXPLAIN ('+('ESS_DIAGNOSTICS, ' if diag else '')+'FORMAT JSON) '+query).fetchone()[0][0]
  base=explain();result['no_extstats']=base
  def deploy(names):
   for n in ['s1_ab','s1_bc']:c.execute('DROP STATISTICS IF EXISTS '+n)
   for n in names:c.execute('CREATE STATISTICS '+n+' (mcv) ON '+('a,b' if n=='s1_ab' else 'b,c')+' FROM s1_fixture')
   c.execute('ANALYZE s1_fixture')
   return dict(c.execute("SELECT stxname,oid FROM pg_statistic_ext WHERE stxrelid='s1_fixture'::regclass"))
  orders=[['s1_ab','s1_bc'],['s1_bc','s1_ab']];first=deploy(orders[0]);result['orders']=[]
  for order in orders:
   c.execute("SET ess.whatif_stats_enabled=on")
   values=','.join(str(first[n]) for n in order)
   c.execute("SELECT set_config('ess.whatif_stats_subset',%s,false),set_config('ess.whatif_stats_priority',%s,false)",(values,values))
   e=explain();assert e['Plan']==explain(False)['Plan'];d=e['ESS Diagnostics'];assert d['Status']=='complete'
   chosen=[x['stat_oid'] for x in d['Events'] if x['type']=='mcv_selection'];assert chosen==[first[order[0]]]
   clauses=[x['clause_index'] for x in d['Events'] if x['type']=='mcv_clause'];assert len(clauses)==(3 if order[0]=='s1_ab' else 2)
   result['orders'].append({'order':order,'whatif':e,'clauses':clauses})
  c.execute("SET ess.whatif_stats_subset=''; SET ess.whatif_stats_priority=''");assert explain()['Plan']==base['Plan'];result['empty_overlay_equals_no_extstats']=True
  for record in result['orders']:
   c.execute('SET ess.whatif_stats_enabled=off');actual=deploy(record['order']);e=explain();assert e['Plan']==record['whatif']['Plan']
   assert [x['stat_oid'] for x in e['ESS Diagnostics']['Events'] if x['type']=='mcv_selection']==[actual[record['order'][0]]]
   record['physical']=e;record['physical_equals_whatif']=True
  result['errors']=[]
  # Assertions are failures if these invalid interfaces silently succeed.
  for label,statement in [('non_json','EXPLAIN (ESS_DIAGNOSTICS) '+query),('not_included_true_cost','EXPLAIN (TRUE_COST, FORMAT JSON) '+query)]:
   try:c.execute(statement)
   except psycopg.Error as e:result['errors'].append({'case':label,'sqlstate':e.sqlstate,'message':str(e)})
   else:raise AssertionError(label)
  c.execute("SET ess.analyze_sample_logical_context='wrong'")
  try:c.execute('ANALYZE s1_fixture')
  except psycopg.Error as e:result['errors'].append({'case':'context_mismatch','sqlstate':e.sqlstate,'message':str(e)})
  else:raise AssertionError('context mismatch accepted')
  c.execute('RESET ess.analyze_sample_logical_import; RESET ess.analyze_sample_logical_context')
  assert 'ESS Diagnostics' not in explain(False);c.execute('DROP TABLE s1_fixture CASCADE')
 result['seconds']=time.monotonic()-start;write(out/'interfaces.json',result);print('synthetic interfaces passed',flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--dsn',required=True);p.add_argument('--out',required=True,type=Path);a=p.parse_args();run(a.dsn,a.out)
