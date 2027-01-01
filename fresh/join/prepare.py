"""Fresh S6 database from verified S1 raw recovery; no old PGDATA or truth cache."""
import argparse,csv,gzip,io,resource
import psycopg
from common import *
S1=ROOT.parent/'prepare'
sys.path.insert(0,str(S1))
prep=module('s1_prepare_s6',S1/'prepare.py')

def run(dsn,s1,maps,r,build):
 start=time.monotonic();r.mkdir(parents=True,exist_ok=True);(r/'runs').mkdir(exist_ok=True);(r/'samples').mkdir(exist_ok=True)
 recovered=s1/'recovered';registry=json.loads((S1/'datasets.json').read_text())['datasets'];spec=registry['dmv11']
 assert sha(recovered/'dmv11.csv')==spec['csv_sha256']
 recovery=json.loads((recovered/'recovery.json').read_text());meta={n:json.loads(gzip.decompress((maps/(n+'-source-ordinals.json.gz')).read_bytes()))['metadata'] for n in COLS}
 result={'source_recovery_sha256':sha(recovered/'recovery.json'),'archive_sha256':recovery['source_archive_sha256'],'steps':[]}
 def step(c,label,sql):
  t=time.monotonic();cur=c.execute(sql);result['steps'].append({'label':label,'seconds':time.monotonic()-t,'status':cur.statusmessage});write_json(r/'runs/preparation-progress.json',result);print(result['steps'][-1],flush=True);return cur
 with psycopg.connect(dsn,autocommit=True) as c:
  assert c.execute("SHOW server_version").fetchone()[0]=='16.14'
  assert c.execute("SELECT count(*) FROM pg_tables WHERE schemaname='public'").fetchone()[0]==0
  c.execute("SET work_mem='128MB'; SET maintenance_work_mem='256MB'; SET default_statistics_target=100; SET max_parallel_workers_per_gather=0")
  c.execute('CREATE TABLE public.dmv11 ('+','.join('"'+n+'" '+t+('' if spec['nullable'] else ' NOT NULL') for n,t in spec['columns'])+')')
  t=time.monotonic()
  with (recovered/'dmv11.csv').open(newline='') as f,c.cursor().copy("COPY public.dmv11 FROM STDIN WITH (FORMAT csv, NULL '')") as cp:
   assert next(csv.reader(f))==spec['source_columns']
   for b in iter(lambda:f.read(1024*1024),''):cp.write(b)
  result['copy_seconds']=time.monotonic()-t
  for table in ('geography','registration_status'):
   types={20:'bigint',701:'double precision',1043:'varchar(64)'}
   c.execute('CREATE TABLE '+table+' ('+','.join('"'+x['name']+'" '+types[x['type_oid']] for x in meta[table]['columns'])+')')
   values=json.loads(gzip.decompress((recovered/(table+'-rows.json.gz')).read_bytes()))
   with c.cursor().copy('COPY '+table+' FROM STDIN') as cp:
    for row in values:cp.write_row(row)
   c.execute('ALTER TABLE '+table+' ADD PRIMARY KEY ('+meta[table]['columns'][0]['name']+')')
   assert c.execute('SELECT count(*) FROM (SELECT '+','.join(COLS[table])+' FROM '+table+' GROUP BY '+','.join(COLS[table])+')q').fetchone()[0]==len(values)
  step(c,'fact',"CREATE TABLE registration AS SELECT d.record_type,d.registration_class,d.body_type,d.fuel_type,d.color,g.geo_id,s.status_id FROM dmv11 d JOIN geography g ON jsonb_build_array(d.state,d.county)=jsonb_build_array(g.state,g.county) JOIN registration_status s ON jsonb_build_array(d.reg_valid_date,d.scofflaw_indicator,d.suspension_indicator,d.revocation_indicator)=jsonb_build_array(s.reg_valid_date,s.scofflaw_indicator,s.suspension_indicator,s.revocation_indicator)")
  c.execute('ALTER TABLE registration ALTER COLUMN geo_id SET NOT NULL, ALTER COLUMN status_id SET NOT NULL, ADD FOREIGN KEY(geo_id) REFERENCES geography, ADD FOREIGN KEY(status_id) REFERENCES registration_status')
  step(c,'geo index','CREATE INDEX registration_geo_id ON registration(geo_id)');step(c,'status index','CREATE INDEX registration_status_id ON registration(status_id)')
  cols=[n for n,_ in spec['columns']];a='jsonb_build_array('+','.join(cols)+')';b='jsonb_build_array('+','.join(ALIASES[OWNER[n]]+'.'+n for n in cols)+')'
  result['multiset_difference']=step(c,'lossless multiset',f'WITH a AS (SELECT {a} v,count(*) n FROM dmv11 GROUP BY 1),b AS (SELECT {b} v,count(*) n FROM '+FROM+' GROUP BY 1) SELECT count(*) FROM ((TABLE a EXCEPT TABLE b) UNION ALL (TABLE b EXCEPT TABLE a))q').fetchone()[0]
  assert result['multiset_difference']==0
  result['counts']={t:c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in COLS}
  assert result['counts']=={'registration':11591877,'geography':1775,'registration_status':4309}
  c.execute('CREATE SCHEMA truth');cols=','.join(COLS['registration'])
  step(c,'fresh full fact frequencies','CREATE TABLE truth.fact_groups AS SELECT '+cols+',count(*)::bigint n FROM registration GROUP BY '+cols)
  c.execute('ANALYZE truth.fact_groups')
  result['samples']={}
  for table in COLS:
   values=json.loads(gzip.decompress((recovered/(table+'-rows.json.gz')).read_bytes()))
   prep.sample(c,table,meta[table],values,r/'samples')
   step(c,'vacuum '+table,'VACUUM (FREEZE) '+table);prep.analyze(c,table,meta[table],r/'samples'/(table+'.bin'))
   result['samples'][table]={**meta[table],'reconstructed_sha256':sha(r/'samples'/(table+'.bin'))}
  configure(c)
  result.update(settings=settings(c),relations=relations(c),ordinary_statistics_sha256=digest(ordinary(c)),schema=[x[0] for x in c.execute("SELECT row_to_json(s) FROM information_schema.columns s WHERE table_schema='public' ORDER BY table_name,ordinal_position")],indexes=[x[0] for x in c.execute("SELECT row_to_json(s) FROM pg_indexes s WHERE schemaname='public' ORDER BY indexname")])
  with gzip.open(ROOT/'evidence/ordinary-statistics.json.gz','wt') as f:json.dump(ordinary(c),f)
 result.update(wall_seconds=time.monotonic()-start,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,research_commit=os.popen('git rev-parse HEAD').read().strip(),build=json.loads(build.read_text()))
 write_json(r/'runs/environment.json',result);write_json(ROOT/'evidence/environment.json',result)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--dsn',required=True);p.add_argument('--build',type=Path,required=True);p.add_argument('--s1',type=Path,required=True);p.add_argument('--maps',type=Path,required=True);p.add_argument('--runtime',type=Path,required=True);a=p.parse_args();run(a.dsn,a.s1,a.maps,a.runtime,a.build)
