"""Bind stable candidates to this connection's current catalog, never old OIDs."""
import hashlib,json
from pathlib import Path
from common import digest,sha

GUCS={'max_parallel_workers_per_gather':'0','max_parallel_workers':'0','enable_indexonlyscan':'off','enable_seqscan':'on','enable_indexscan':'on','enable_bitmapscan':'on'}

def bind(c,name,catalog,s1):
 for k,v in GUCS.items():c.execute('SELECT set_config(%s,%s,false)',(k,v))
 c.execute('SET ess.whatif_stats_enabled=on; SET ess.whatif_stats_trace=off')
 relation=c.execute("SELECT c.oid,c.reltuples,c.relpages FROM pg_class c WHERE c.oid=%s::regclass",('public.'+name,)).fetchone();assert relation
 assert c.execute('SELECT count(*) FROM pg_index WHERE indrelid=%s',(relation[0],)).fetchone()[0]==0
 ordinary=[list(x) for x in c.execute("SELECT attname,null_frac::text,avg_width::text,n_distinct::text,most_common_vals::text,most_common_freqs::text,histogram_bounds::text,correlation::text FROM pg_stats WHERE schemaname='public' AND tablename=%s ORDER BY attname",(name,))]
 assert ordinary==s1['statistics'][name]['ordinary'],('ordinary drift',name)
 actual=c.execute("SELECT e.oid,e.stxname,e.stxstattarget,e.stxkind::text,ARRAY(SELECT a.attname FROM pg_attribute a WHERE a.attrelid=e.stxrelid AND a.attnum=ANY(e.stxkeys) ORDER BY a.attname),d.stxdmcv::text FROM pg_statistic_ext e LEFT JOIN pg_statistic_ext_data d ON d.stxoid=e.oid WHERE e.stxrelid=%s ORDER BY e.oid",(relation[0],)).fetchall()
 byname={x['name']:x for x in catalog};reference={x['name']:x for x in s1['statistics'][name]['objects']}
 assert len(actual)==len(byname) and {r[1] for r in actual}==set(byname)
 bound=[]
 for oid,statname,target,kind,cols,payload in actual:
  x=byname[statname];assert cols==sorted(x['columns']) and target==100 and kind=='{m}'
  h=hashlib.sha256(payload.encode()).hexdigest() if payload is not None else None
  assert h==reference[statname]['payload_sha256'] and (payload is not None)==reference[statname]['payload_present']
  bound.append({**x,'oid':oid,'payload':payload is not None,'payload_sha256':h,'old_oid':reference[statname]['oid']})
 bound.sort(key=lambda x:x['candidate_id'])
 priorities=','.join(str(x['oid']) for x in bound)
 c.execute("SELECT set_config('ess.whatif_stats_subset',%s,false),set_config('ess.whatif_stats_priority',%s,false)",(priorities,priorities))
 assert c.execute("SELECT current_setting('ess.whatif_stats_priority')").fetchone()[0]==priorities
 result={'table':name,'relation_oid':relation[0],'rel_tuples':relation[1],'rel_pages':relation[2],'ordinary_sha256':digest(ordinary),'candidates':bound,'actual_physical_oid_order':[r[1] for r in actual],'configured_canonical_priority':[x['candidate_id'] for x in bound],'all_old_oids_changed':all(x['oid']!=x['old_oid'] for x in bound),'gucs':GUCS,'version':c.execute('SELECT version()').fetchone()[0]}
 result['postgres_binary_sha256']=sha(Path('/proc')/str(c.execute('SELECT pg_backend_pid()').fetchone()[0])/'exe')
 result['settings']=[list(x) for x in c.execute("SELECT name,setting,unit,source FROM pg_settings WHERE name LIKE 'ess.%' OR name IN ('default_statistics_target','autovacuum','max_parallel_workers','max_parallel_workers_per_gather','enable_indexonlyscan','enable_seqscan','enable_indexscan','enable_bitmapscan','server_encoding','lc_collate','lc_ctype','extra_float_digits') ORDER BY name")]
 return result
