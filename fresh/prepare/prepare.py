"""Fresh seven-table S1 database, sample encoding and 216-object statistics.

Inputs: source-derived CSV/rows from restore.py and committed header maps.
No workload coefficients, Test queries, old database or old binary are read.
"""
import argparse,csv,gzip,hashlib,io,json,resource,struct,sys,time
from pathlib import Path
import psycopg
from psycopg import sql
from restore import ROOT,digest,sha,write

ORDINARY="""SELECT attname,null_frac::text,avg_width::text,n_distinct::text,
most_common_vals::text,most_common_freqs::text,histogram_bounds::text,correlation::text
FROM pg_stats WHERE schemaname='public' AND tablename=%s ORDER BY attname"""

def crc32c(b):
 table=[]
 for i in range(256):
  for _ in range(8):i=(i>>1)^(0x82f63b78 if i&1 else 0)
  table.append(i)
 crc=0xffffffff
 for v in b:crc=table[(crc^v)&255]^(crc>>8)
 return crc^0xffffffff

def encode(header,rows):
 assert sys.byteorder=='little'
 b=bytearray(b'ESSLOG01')
 def u(n):b.extend(struct.pack('=I',n))
 def text(s):x=s.encode();u(len(x));b.extend(x)
 u(1);u(header['server_version_num']);text(header['server_version']);text(header['context']);text(header['relation_identity'])
 u(header['natts']);u(header['sample_target']);u(header['tuple_count']);b.extend(struct.pack('=d',header['totalrows']))
 for c in header['columns']:
  u(c['type_oid']);b.extend(struct.pack('=i',c['typmod']));u(c['collation_oid']);b.append(c['dropped']);text(c['name'])
 assert len(b)==header['descriptor_end']
 assert len(rows)==header['tuple_count']
 for row in rows:
  assert len(row)==header['natts']
  for v in row:
   b.append(v is None)
   if v is not None:text(v)
 b.extend(struct.pack('=I',crc32c(b)));return b

def sample(c,name,meta,rows,out):
 # PostgreSQL owns type-input/type-output conversion; ordinal is not sampled.
 c.execute('CREATE TEMP TABLE sample_encode (ordinal bigint, LIKE public.'+name+')')
 with c.cursor().copy('COPY sample_encode FROM STDIN') as cp:
  for i,row in enumerate(rows):cp.write_row((i,)+tuple(row))
 cols=','.join('"'+x['name']+'"::text' for x in meta['columns'])
 textrows=c.execute('SELECT '+cols+' FROM sample_encode ORDER BY ordinal').fetchall()
 c.execute('DROP TABLE sample_encode')
 b=encode(meta,textrows);h=hashlib.sha256(b).hexdigest()
 (out/(name+'.bin')).write_bytes(b)
 assert len(b)==meta['file_bytes'] and h==meta['sha256'],('REENCODING_MISMATCH',name,h,meta['sha256'])
 return {'bytes':len(b),'sha256':h,'historical_bytes_equal':True,'postgresql_type_io_used':True}

def analyze(c,name,meta,path):
 c.execute("SELECT set_config('ess.analyze_sample_logical_context',%s,false),set_config('ess.analyze_sample_logical_import',%s,false)",(meta['context'],str(path)))
 try:c.execute('ANALYZE public.'+name)
 finally:c.execute('RESET ess.analyze_sample_logical_import; RESET ess.analyze_sample_logical_context')

def snapshot(c,name):
 ordinary=[list(x) for x in c.execute(ORDINARY,(name,))]
 raw=[x[0] for x in c.execute("SELECT row_to_json(s) FROM pg_statistic s WHERE starelid=%s::regclass ORDER BY staattnum,stainherit",('public.'+name,))]
 objects=[]
 for oid,stname,keys,target,payload in c.execute("SELECT e.oid,e.stxname,e.stxkeys::text,e.stxstattarget,d.stxdmcv::text FROM pg_statistic_ext e LEFT JOIN pg_statistic_ext_data d ON d.stxoid=e.oid WHERE e.stxrelid=%s::regclass ORDER BY e.oid",('public.'+name,)):
  items,norm=c.execute("SELECT count(i.values)::int,md5(coalesce(string_agg(jsonb_build_array(i.values::text,i.nulls,i.frequency,i.base_frequency)::text,E'\n' ORDER BY i.values::text,i.nulls::text),'')) FROM pg_statistic_ext_data d LEFT JOIN LATERAL pg_mcv_list_items(d.stxdmcv)i ON true WHERE d.stxoid=%s",(oid,)).fetchone()
  objects.append({'name':stname,'oid':oid,'keys':keys,'target':target,'payload_present':payload is not None,'payload_sha256':hashlib.sha256(payload.encode()).hexdigest() if payload else None,'items':items,'digest_md5':norm})
 return {'ordinary':ordinary,'ordinary_sha256':digest(ordinary),'raw_pg_statistic':raw,'objects':objects}

def create_stats(c,name,catalog):
 for x in catalog:
  c.execute(sql.SQL('CREATE STATISTICS public.{} (mcv) ON {} FROM public.{}').format(sql.Identifier(x['name']),sql.SQL(',').join(map(sql.Identifier,x['columns'])),sql.Identifier(name)))
  c.execute(sql.SQL('ALTER STATISTICS public.{} SET STATISTICS 100').format(sql.Identifier(x['name'])))

def run(dsn,recovered,maps,out):
 start=time.monotonic();out.mkdir(parents=True,exist_ok=True);registry=json.loads((ROOT/'datasets.json').read_text())['datasets'];catalog=json.loads((ROOT/'candidates.json').read_text())
 specs={p.name.removesuffix('-source-ordinals.json.gz'):json.loads(gzip.decompress(p.read_bytes())) for p in maps.glob('*-source-ordinals.json.gz')}
 result={'steps':[],'samples':{},'tables':{},'statistics':{},'source_base':'0d1c00c624fa7367d4a895f44381887757289682'}
 def step(c,label,q):
  t=time.monotonic();cur=c.execute(q);r={'step':label,'status':cur.statusmessage,'seconds':time.monotonic()-t};result['steps'].append(r);write(out/'progress.json',result);print(r,flush=True);return cur
 with psycopg.connect(dsn,autocommit=True) as c:
  assert c.execute("SELECT count(*) FROM pg_tables WHERE schemaname='public'").fetchone()[0]==0,'Fresh empty task database required'
  assert c.execute("SELECT current_setting('server_version'),(SELECT datcollate FROM pg_database WHERE datname=current_database()),current_setting('server_encoding')").fetchone()==('16.14','C','UTF8')
  c.execute("SET work_mem='128MB'; SET maintenance_work_mem='256MB'; SET default_statistics_target=100; SET max_parallel_workers_per_gather=0; SET max_parallel_workers=0")
  for name,s in registry.items():
   ddl=','.join('"'+n+'" '+t+('' if s['nullable'] else ' NOT NULL') for n,t in s['columns'])
   c.execute('CREATE TABLE public.'+name+' ('+ddl+')')
   t=time.monotonic();count=0
   with (recovered/(name+'.csv')).open(newline='') as f,c.cursor().copy('COPY public.'+name+" FROM STDIN WITH (FORMAT csv, NULL '')") as cp:
    reader=csv.reader(f);assert next(reader)==s['source_columns'];buf=io.StringIO();writer=csv.writer(buf,lineterminator='\n')
    for row in reader:
     assert len(row)==len(s['columns'])
     writer.writerow(row);count+=1
     if buf.tell()>262144:cp.write(buf.getvalue());buf.seek(0);buf.truncate(0)
    cp.write(buf.getvalue())
   assert count==s['expected_rows'];result['steps'].append({'step':'COPY '+name,'rows':count,'seconds':time.monotonic()-t});write(out/'progress.json',result);print(result['steps'][-1],flush=True)
  # Entire dimensions are recoverable from their complete ordered samples.
  for name in ['geography','registration_status']:
   h=specs[name]['metadata'];types={20:'bigint',701:'double precision',1043:'varchar(64)'}
   c.execute('CREATE TABLE '+name+' ('+','.join('"'+x['name']+'" '+types[x['type_oid']] for x in h['columns'])+')')
   rows=json.loads(gzip.decompress((recovered/(name+'-rows.json.gz')).read_bytes()))
   with c.cursor().copy('COPY '+name+' FROM STDIN') as cp:
    for r in rows:cp.write_row(r)
   c.execute('ALTER TABLE '+name+' ADD PRIMARY KEY ('+h['columns'][0]['name']+')')
  step(c,'build fact',"""CREATE TABLE registration AS SELECT d.record_type,d.registration_class,d.body_type,d.fuel_type,d.color,g.geo_id,s.status_id FROM dmv11 d JOIN geography g ON jsonb_build_array(d.state,d.county)=jsonb_build_array(g.state,g.county) JOIN registration_status s ON jsonb_build_array(d.reg_valid_date,d.scofflaw_indicator,d.suspension_indicator,d.revocation_indicator)=jsonb_build_array(s.reg_valid_date,s.scofflaw_indicator,s.suspension_indicator,s.revocation_indicator)""")
  c.execute('ALTER TABLE registration ALTER COLUMN geo_id SET NOT NULL, ALTER COLUMN status_id SET NOT NULL, ADD FOREIGN KEY(geo_id) REFERENCES geography, ADD FOREIGN KEY(status_id) REFERENCES registration_status')
  step(c,'fact geo index','CREATE INDEX registration_geo_id ON registration(geo_id)');step(c,'fact status index','CREATE INDEX registration_status_id ON registration(status_id)')
  # Compare grouped complete original tuples and multiplicities in both directions.
  cols=[n for n,_ in registry['dmv11']['columns']];dim={'state':'g','county':'g','reg_valid_date':'s','scofflaw_indicator':'s','suspension_indicator':'s','revocation_indicator':'s'}
  left='jsonb_build_array('+','.join(cols)+')';right='jsonb_build_array('+','.join(dim.get(n,'r')+'.'+n for n in cols)+')'
  query=f"WITH a AS (SELECT {left} v,count(*) n FROM dmv11 GROUP BY 1),b AS (SELECT {right} v,count(*) n FROM registration r JOIN geography g USING(geo_id) JOIN registration_status s USING(status_id) GROUP BY 1) SELECT count(*) FROM ((TABLE a EXCEPT TABLE b) UNION ALL (TABLE b EXCEPT TABLE a))d"
  result['join_multiset_differences']=step(c,'verify join multiset',query).fetchone()[0];assert result['join_multiset_differences']==0
  for name,s in specs.items():
   h=s['metadata'];rows=json.loads(gzip.decompress((recovered/(name+'-rows.json.gz')).read_bytes()))
   result['samples'][name]=sample(c,name,h,rows,out)
   step(c,'vacuum '+name,'VACUUM (FREEZE) public.'+name)
   create_stats(c,name,catalog[name]);t=time.monotonic();analyze(c,name,h,out/(name+'.bin'))
   result['statistics'][name]=snapshot(c,name);result['tables'][name]={'actual_rows':c.execute('SELECT count(*) FROM public.'+name).fetchone()[0],'sample_totalrows':h['totalrows'],'analyze_seconds':time.monotonic()-t}
   write(out/'progress.json',result);print('stats restored',name,len(catalog[name]),flush=True)
  result['settings']=[x[0] for x in c.execute('SELECT row_to_json(s) FROM (SELECT name,setting,unit,source FROM pg_settings ORDER BY name)s')]
  result['relations']=[x[0] for x in c.execute("SELECT row_to_json(s) FROM (SELECT relname,relkind,reltuples,relpages,relallvisible,pg_relation_size(oid) bytes FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind IN ('r','i') ORDER BY relname)s")]
  result['indexes']=[x[0] for x in c.execute("SELECT row_to_json(s) FROM pg_indexes s WHERE schemaname='public' ORDER BY indexname")]
 result.update(wall_seconds=time.monotonic()-start,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
 write(out/'preparation.json',result)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--dsn',required=True);p.add_argument('--recovered',type=Path,required=True);p.add_argument('--maps',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
 a=p.parse_args();run(a.dsn,a.recovered,a.maps,a.out)
