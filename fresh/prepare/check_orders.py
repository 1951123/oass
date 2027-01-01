"""Same frozen sample, reverse physical creation order, exact statistics checks."""
import argparse,json,time
from pathlib import Path
import psycopg
from psycopg import sql
from prepare import analyze,create_stats,snapshot
from restore import ROOT,write

def run(dsn,prepared,maps,out):
 import gzip
 start=time.monotonic();base=json.loads((prepared/'preparation.json').read_text());catalog=json.loads((ROOT/'candidates.json').read_text());result={'tables':{}}
 with psycopg.connect(dsn,autocommit=True) as c:
  for name,objects in catalog.items():
   t=time.monotonic()
   for x in objects:c.execute(sql.SQL('DROP STATISTICS public.{}').format(sql.Identifier(x['name'])))
   rev=list(reversed(objects));create_stats(c,name,rev)
   meta=json.loads(gzip.decompress((maps/(name+'-source-ordinals.json.gz')).read_bytes()))['metadata']
   analyze(c,name,meta,prepared/(name+'.bin'));current=snapshot(c,name)
   oid_order=[x['name'] for x in current['objects']];expected=[x['name'] for x in rev];assert oid_order==expected
   before={x['name']:x for x in base['statistics'][name]['objects']}
   changed=[x['name'] for x in current['objects'] if any(x[k]!=before[x['name']][k] for k in ['payload_present','payload_sha256','items','digest_md5'])]
   result['tables'][name]={'objects':len(objects),'actual_oid_order':oid_order,'actual_oids':[x['oid'] for x in current['objects']],'reverse_oid_order_verified':True,'ordinary_equal':current['ordinary']==base['statistics'][name]['ordinary'],'payload_differences':changed,'seconds':time.monotonic()-t}
   write(out,result);print(name,result['tables'][name]['ordinary_equal'],'payload differences',len(changed),flush=True)
 result['seconds']=time.monotonic()-start;write(out,result)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--dsn',required=True);p.add_argument('--prepared',type=Path,required=True);p.add_argument('--maps',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
 a=p.parse_args();run(a.dsn,a.prepared,a.maps,a.out)
