"""One table-owning process per dataset; actual native diagnostics EXPLAIN, chunk resumable."""
import argparse,collections,gzip,hashlib,json,os,resource,time
from pathlib import Path
import numpy as np
import psycopg
from psycopg import sql
from common import sha,digest,rows,write
from binding import GUCS
from data import Data

def ordinary(c,n):return [list(x) for x in c.execute("SELECT attname,null_frac::text,avg_width::text,n_distinct::text,most_common_vals::text,most_common_freqs::text,histogram_bounds::text,correlation::text FROM pg_stats WHERE schemaname='public' AND tablename=%s ORDER BY attname",(n,))]
def relation(c,n):return list(c.execute('SELECT oid,reltuples,relpages,relallvisible,pg_relation_size(oid) FROM pg_class WHERE oid=%s::regclass',('public.'+n,)).fetchone())
def physical_identity(plan):return {k:v for k,v in plan.items() if k not in ('Startup Cost','Total Cost','Plan Rows','Plan Width')}
def predictions(data,order):
 occupied=np.zeros((len(data.truth),max(max(e) for e in data.endpoint_indices)+1),dtype=bool);accepted=np.zeros_like(data.eligible);counts=np.zeros(len(data.truth),dtype=np.uint8)
 for cid in order:
  j=data.index[cid];a,b=data.endpoint_indices[j];use=data.eligible[:,j]&~occupied[:,a]&~occupied[:,b];occupied[use,a]=True;occupied[use,b]=True;accepted[:,j]=use;counts+=use
 remainder=data.base_sel.copy();product=np.ones(len(data.truth))
 for j in range(len(data.ids)):
  use=accepted[:,j];remainder[use]/=data.simple[use,j];product[use]*=data.stat[use,j]
 raw=data.rel_tuples*(product*remainder);raw[counts==0]=data.baseline_raw[counts==0]
 return np.minimum(np.maximum(np.rint(raw),1.),1e100),accepted,counts

def deploy(c,n,order,catalog,meta,sample,reference,expected_relation):
 c.execute('SET ess.whatif_stats_enabled=off; RESET ess.whatif_stats_subset; RESET ess.whatif_stats_priority; SET ess.whatif_stats_trace=off')
 for st, in c.execute('SELECT stxname FROM pg_statistic_ext WHERE stxrelid=%s::regclass',('public.'+n,)).fetchall():c.execute(sql.SQL('DROP STATISTICS public.{}').format(sql.Identifier(st)))
 for cid in order:
  obj=catalog[cid];c.execute(sql.SQL('CREATE STATISTICS public.{} (mcv) ON {} FROM public.{}').format(sql.Identifier(obj['name']),sql.SQL(',').join(map(sql.Identifier,obj['columns'])),sql.Identifier(n)))
  c.execute(sql.SQL('ALTER STATISTICS public.{} SET STATISTICS 100').format(sql.Identifier(obj['name'])))
 c.execute("SELECT set_config('ess.analyze_sample_logical_context',%s,false),set_config('ess.analyze_sample_logical_import',%s,false)",(meta['context'],str(sample)))
 try:c.execute(sql.SQL('ANALYZE public.{}').format(sql.Identifier(n)))
 finally:c.execute('RESET ess.analyze_sample_logical_context; RESET ess.analyze_sample_logical_import')
 assert ordinary(c,n)==reference['ordinary'],'ordinary statistics drift'
 rel=relation(c,n);assert rel==expected_relation,('relation state drift',rel,expected_relation)
 actual=c.execute("SELECT e.oid,e.stxname,e.stxstattarget,e.stxkind::text,ARRAY(SELECT a.attname FROM pg_attribute a WHERE a.attrelid=e.stxrelid AND a.attnum=ANY(e.stxkeys) ORDER BY a.attname),d.stxdmcv::text FROM pg_statistic_ext e LEFT JOIN pg_statistic_ext_data d ON d.stxoid=e.oid WHERE e.stxrelid=%s ORDER BY e.oid",(rel[0],)).fetchall()
 assert [x[1] for x in actual]==[catalog[cid]['name'] for cid in order],'relative OID order mismatch'
 ref={r['name']:r for r in reference['objects']};bound=[]
 for cid,(oid,name,target,kind,cols,payload) in zip(order,actual):
  h=hashlib.sha256(payload.encode()).hexdigest() if payload is not None else None
  assert h==ref[name]['payload_sha256'] and target==100 and kind=='{m}' and cols==sorted(catalog[cid]['columns'])
  bound.append({'candidate_id':cid,'oid':oid,'payload_sha256':h,'payload':payload is not None})
 assert c.execute("SELECT current_setting('ess.whatif_stats_enabled')").fetchone()[0]=='off'
 return bound

def run(a):
 started=time.monotonic();n=a.dataset;matrix=json.loads(a.matrix.read_text());data=Data(a.coefficients,n,'test');workload=list(rows(a.coefficients/'inputs'/f'{n}-test.jsonl.gz'));assert len(workload)==10000
 configs={d['id']:d for d in matrix['deployments'] if d['dataset']==n};risk=json.loads((a.risks/(n+'.json')).read_text());assert risk['matrix_sha256']==sha(a.matrix)
 for e in risk['extra_orders']:
  d=configs.setdefault(e['deployment'],{'id':e['deployment'],'dataset':n,'order':e['order'],'rq1_arms':[],'rq2_roles':{}});d.setdefault('witness_roles',[]).append({'set_id':e['set_id'],'role':e['role']})
 directory=a.out/n;directory.mkdir(parents=True,exist_ok=True);write(directory/'configurations.json',list(configs.values()))
 prep=json.loads((a.s1/'database/preparation.json').read_text());meta=json.loads(gzip.decompress((a.maps/(n+'-source-ordinals.json.gz')).read_bytes()))['metadata'];sample=a.s1/'database'/(n+'.bin');assert sha(sample)==prep['samples'][n]['sha256']
 catalog={c['candidate_id']:c for c in data.catalog};errors=(directory/'mismatches.jsonl').open('a');summaries=[]
 with psycopg.connect(a.dsn,autocommit=True) as c:
  c.prepare_threshold=None
  for k,v in GUCS.items():c.execute('SELECT set_config(%s,%s,false)',(k,v))
  c.execute('SET ess.whatif_stats_enabled=off; RESET ess.whatif_stats_subset; RESET ess.whatif_stats_priority; SET ess.whatif_stats_trace=off')
  expected=relation(c,n);ctx=matrix['contexts'][n]
  assert expected[:3]==[ctx['relation_oid'],ctx['reltuples'],ctx['relpages']]
  assert c.execute('SELECT count(*) FROM pg_index WHERE indrelid=%s',(expected[0],)).fetchone()[0]==0
  binary=sha(Path('/proc')/str(c.execute('SELECT pg_backend_pid()').fetchone()[0])/'exe');assert binary==ctx['binary_sha256']
  settings=[list(x) for x in c.execute('SELECT name,setting,unit,source FROM pg_settings ORDER BY name')]
  assert c.execute("SELECT current_setting('autovacuum')").fetchone()[0]=='off'
  context={'matrix_context':ctx,'relation':expected,'settings':settings,'binary_sha256':binary,'workload_sha256':sha(a.coefficients/'inputs'/f'{n}-test.jsonl.gz'),'coefficients_identity':data.provenance['s2_identity']}
  if (directory/'context.json').exists():assert json.loads((directory/'context.json').read_text())==context
  else:write(directory/'context.json',context)
  # Every unique physical identity is retained once; observation cells point to it.
  planfile=directory/'plans.jsonl';plans={}
  if planfile.exists():
   for l in planfile.read_text().splitlines():v=json.loads(l);plans[v['sha256']]=v['id']
  planout=planfile.open('a')
  configs=sorted(configs.values(),key=lambda x:(not bool(x['rq1_arms']),x['id']))
  for ci,conf in enumerate(configs):
   root=directory/conf['id'];root.mkdir(exist_ok=True);done=root/'done.json'
   if done.exists():
    row=json.loads(done.read_text());assert row['context_sha256']==digest(context) and row['order']==conf['order'];summaries.append(row);continue
   t=time.monotonic();bound=deploy(c,n,conf['order'],catalog,meta,sample,prep['statistics'][n],expected);oidmap={b['oid']:data.index[b['candidate_id']] for b in bound}
   deployment={'order':conf['order'],'objects':bound,'context_sha256':digest(context)}
   # Rebinding after a restart is harmless; every chunk retains its own object map.
   pred,accepted,counts=predictions(data,conf['order']);total_mismatch=0;total_exploit=0
   for begin in range(0,10000,1000):
    stem=f'chunk-{begin//1000:02d}';record=root/(stem+'.json');arrfile=root/(stem+'.npz')
    if record.exists():
     r=json.loads(record.read_text());assert r['sha256']==sha(arrfile) and r['context_sha256']==digest(context);total_mismatch+=r['mismatches'];total_exploit+=r['exploitation_mismatches'];continue
    chunkstart=time.monotonic();values=np.zeros((1000,8),dtype=np.float64);bad=badex=0
    for offset in range(0,1000,100):
     qs=workload[begin+offset:begin+offset+100]
     with c.pipeline():cursors=[c.execute('EXPLAIN (ESS_DIAGNOSTICS, FORMAT JSON) '+q['sql']) for q in qs]
     for local,(q,cur) in enumerate(zip(qs,cursors)):
      i=begin+offset+local;doc=cur.fetchone()[0][0];p=doc['Plan'];diag=doc['ESS Diagnostics'];assert diag['Status']=='complete' and diag['Event Count']==len(diag['Events'])
      base=[e for e in diag['Events'] if e['type']=='base_estimate'];assert len(base)==1 and base[0]['relation_oid']==expected[0] and base[0]['rel_tuples']==expected[1] and base[0]['rows_postclamp']==p['Plan Rows']
      assert p['Node Type']=='Seq Scan' and not p.get('Parallel Aware') and not p.get('Plans')
      selects=[e for e in diag['Events'] if e['type']=='mcv_selection'];actual=sorted(oidmap[e['stat_oid']] for e in selects);want=np.flatnonzero(accepted[i]).tolist()
      if p['Plan Rows']!=pred[i] or actual!=want:
       errors.write(json.dumps({'config':conf['id'],'source_index':i,'query_id':q['query_id'],'predicted':float(pred[i]),'expected_mcv':want,'actual_mcv':actual,'response':doc})+'\n');errors.flush()
      bad+=p['Plan Rows']!=pred[i];badex+=actual!=want
      identity=physical_identity(p);h=digest(identity)
      if h not in plans:
       plans[h]=len(plans);planout.write(json.dumps({'id':plans[h],'sha256':h,'plan':identity})+'\n');planout.flush()
      values[offset+local]=[p['Plan Rows'],p['Startup Cost'],p['Total Cost'],plans[h],base[0]['nrows_preclamp'],base[0]['selectivity'],len(actual),pred[i]]
    np.savez_compressed(arrfile,values=values,source_indices=np.arange(begin,begin+1000),accepted_match_size=counts[begin:begin+1000])
    write(record,{'begin':begin,'n':1000,'sha256':sha(arrfile),'seconds':time.monotonic()-chunkstart,'context_sha256':digest(context),'deployment':deployment,'mismatches':int(bad),'exploitation_mismatches':int(badex),'source_rows':[q['query_id'] for q in workload[begin:begin+1000]]})
    total_mismatch+=bad;total_exploit+=badex
   assert relation(c,n)==expected and ordinary(c,n)==prep['statistics'][n]['ordinary']
   row={'id':conf['id'],'order':conf['order'],'context_sha256':digest(context),'observations':10000,'status':'COMPLETE','mismatches':int(total_mismatch),'exploitation_mismatches':int(total_exploit),'seconds':time.monotonic()-t,'objects':bound};write(done,row);summaries.append(row)
   write(directory/'progress.json',{'completed':len(summaries),'total':len(configs),'seconds':time.monotonic()-started,'mismatches':sum(x['mismatches'] for x in summaries),'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
   print(n,len(summaries),'/',len(configs),'sec',round(time.monotonic()-started,1),'mismatch',total_mismatch,flush=True)
  planout.close();errors.close()
 write(directory/'summary.json',{'status':'COMPLETE','configs':len(summaries),'observations':10000*len(summaries),'mismatches':sum(r['mismatches'] for r in summaries),'exploitation_mismatches':sum(r['exploitation_mismatches'] for r in summaries),'seconds':time.monotonic()-started,'configuration_seconds':sum(r['seconds'] for r in summaries),'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--dsn',required=True);p.add_argument('--dataset',required=True)
 for name in ('matrix','coefficients','risks','s1','maps','out'):p.add_argument('--'+name,type=Path,required=True)
 run(p.parse_args())
