"""Standalone source-only recovery. No research/advisor imports or old samples."""
import argparse,csv,gzip,hashlib,io,json,math,resource,tarfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def sha(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def key(row):return tuple(('null',) if v is None else ('float8',v.hex()) if isinstance(v,float) else (type(v).__name__,v) for v in row)
def write(path,x):path.write_text(json.dumps(x,indent=2)+'\n')

def restore(archive,maps,out):
 start=time.monotonic();out.mkdir(parents=True,exist_ok=True)
 registry=json.loads((ROOT/'datasets.json').read_text());assert sha(archive)==registry['archive_sha256']
 specs={p.name.removesuffix('-source-ordinals.json.gz'):json.loads(gzip.decompress(p.read_bytes())) for p in maps.glob('*-source-ordinals.json.gz')}
 assert len(specs)==7
 needed={}
 for s in specs.values():needed.setdefault(s['source_member'],set()).update(s['ordered_source_ordinals'])
 captured={n:{} for n in needed};counts={}
 with tarfile.open(archive,'r|gz') as tar:
  for entry in tar:
   name=entry.name.removeprefix('./')
   if name not in needed:continue
   dataset,spec=next((n,s) for n,s in registry['datasets'].items() if s['csv_member']==name)
   dest=out/(dataset+'.csv');h=hashlib.sha256()
   with dest.open('wb') as f:
    stream=tar.extractfile(entry)
    for block in iter(lambda:stream.read(1024*1024),b''):h.update(block);f.write(block)
   assert h.hexdigest()==spec['csv_sha256']
   with dest.open(newline='') as f:
    r=csv.reader(f);assert next(r)==spec['source_columns']
    for ordinal,row in enumerate(r,1):
     if ordinal not in needed[name]:continue
     row=tuple(None if v=='' else float(v) if t=='DOUBLE PRECISION' else v for v,(_,t) in zip(row,spec['columns']))
     assert len(row)==len(spec['columns']) and all(not isinstance(v,float) or math.isfinite(v) for v in row)
     captured[name][ordinal]=row
   assert ordinal==spec['expected_rows'];assert len(captured[name])==len(needed[name]);counts[dataset]=ordinal
   print('source verified',dataset,ordinal,flush=True)
 recovered={}
 for name,ix in [('geography',(2,3)),('registration_status',(6,8,9,10))]:
  s=specs[name];recovered[name]=[(ident,)+tuple(captured[s['source_member']][pos][i] for i in ix) for ident,pos in zip(s['ordered_ids'],s['ordered_source_ordinals'])]
 geo={key(r[1:]):r[0] for r in recovered['geography']};status={key(r[1:]):r[0] for r in recovered['registration_status']}
 for name,s in specs.items():
  if name in recovered:continue
  rows=[captured[s['source_member']][pos] for pos in s['ordered_source_ordinals']]
  if name=='registration':rows=[(r[0],r[1],r[4],r[5],r[7],geo[key((r[2],r[3]))],status[key((r[6],r[8],r[9],r[10]))]) for r in rows]
  recovered[name]=rows
 result={'source_archive_sha256':sha(archive),'source_counts':counts,'samples':{},'reads_old_sample':False,'reads_old_pgdata':False}
 for name,rows in recovered.items():
  with gzip.open(out/(name+'-rows.json.gz'),'wt') as f:json.dump(rows,f,separators=(',',':'),allow_nan=False)
  result['samples'][name]={'rows':len(rows),'ordered_typed_sha256':digest([key(r) for r in rows]),'metadata_sha256':digest(specs[name]['metadata'])}
 result.update(wall_seconds=time.monotonic()-start,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
 write(out/'recovery.json',result)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--maps',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
 a=p.parse_args();restore(a.archive,a.maps,a.out)
