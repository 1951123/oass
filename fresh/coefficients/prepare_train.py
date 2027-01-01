"""Decode only the Train partitions for acquisition; preserve occurrence order."""
import argparse,collections,gzip,hashlib,io,itertools,json,math,pickle,tarfile,time
from pathlib import Path
from common import ROOT,digest,sha,write,emit
Query=collections.namedtuple('Query','predicates ncols');Label=collections.namedtuple('Label','cardinality selectivity')
class ArchiveUnpickler(pickle.Unpickler):
 def find_class(self,module,name):
  if module=='lecarb.workload.workload' and name in ('Query','Label'):return {'Query':Query,'Label':Label}[name]
  return super().find_class(module,name)

def scalar(v):
 if type(v).__module__.startswith('numpy'):v=v.item()
 if isinstance(v,bool) or not isinstance(v,(str,int,float)):raise ValueError('unsupported scalar')
 if isinstance(v,float) and not math.isfinite(v):raise ValueError('nonfinite scalar')
 return v

def render(q,name,spec,index,label):
 schema=dict(zip(spec['source_columns'],spec['columns'],strict=True));terms=[];predicates=[];groups={};i=0
 for source,expr in q.predicates.items():
  if expr is None:continue
  col,type_=schema[source];op,v=expr
  def lit(v):return str(v) if type_=='DOUBLE PRECISION' else "'"+str(v).replace("'","''")+"'"
  if op=='[]':
   v=[scalar(v[0]),scalar(v[1])];terms.append(f'"{col}" BETWEEN {lit(v[0])} AND {lit(v[1])}');groups[col]=[i,i+1];i+=2
  elif op in ('=','<','<=','>','>='):
   v=scalar(v);terms.append(f'"{col}" {op} {lit(v)}');groups[col]=[i];i+=1
  else:raise ValueError(('unsupported predicate',op))
  predicates.append({'column':source,'operator':op,'value':v})
 if not terms:raise ValueError('empty predicate')
 truth=int(label.cardinality);assert truth==label.cardinality and truth>=0
 sql=f'SELECT * FROM public.{name} WHERE '+ ' AND '.join(terms)+';'
 return {'query_id':f'arecel:{name}:train:{index:06d}','source_index':index,'sql':sql,'sql_sha256':hashlib.sha256(sql.encode()).hexdigest(),'predicates':predicates,'groups':groups,'truth_rows':truth,'weight':1}

def run(archive,s1_config,out):
 start=time.monotonic();out.mkdir(parents=True,exist_ok=True);registry=json.loads((ROOT/'inputs.json').read_text());assert sha(archive)==registry['archive_sha256']
 s1=json.loads((s1_config/'candidates.json').read_text());specs=json.loads((s1_config/'datasets.json').read_text())['datasets'];parts={};report={'datasets':{},'archive_sha256':sha(archive)}
 with tarfile.open(archive,'r|gz') as tar:
  for entry in tar:
   member=entry.name.removeprefix('./')
   if member not in registry['members']:continue
   raw=tar.extractfile(entry).read();assert hashlib.sha256(raw).hexdigest()==registry['members'][member]
   container=ArchiveUnpickler(io.BytesIO(raw)).load();parts[member]=container['train'];del container
 for name,spec in specs.items():
  qs=parts[f'data/{name}/workload/base.pkl'];truth=parts[f'data/{name}/workload/base-original-label.pkl'];assert len(qs)==len(truth)==100000
  pairs=set();counts=collections.Counter();path=out/(name+'-train.jsonl.gz');assert not path.exists(),'do not overwrite input'
  with gzip.open(path,'wt',compresslevel=1) as f:
   for i,(q,t) in enumerate(zip(qs,truth)):
    r=render(q,name,spec,i,t);pairs.update(itertools.combinations(sorted(r['groups']),2));counts['occurrences']+=1;counts['truth_zero']+=r['truth_rows']==0;counts['between_occurrences']+=any(p['operator']=='[]' for p in r['predicates']);emit(f,r)
  expected={tuple(x['columns']) for x in s1[name]};assert pairs==expected,(name,'candidate universe mismatch')
  bypair={tuple(x['columns']):x for x in s1[name]};catalog=[{'candidate_id':name+':mcv100:'+'_'.join(pair),'columns':list(pair),'name':bypair[pair]['name'],'table':name} for pair in sorted(pairs)]
  write(out/(name+'-catalog.json'),catalog);report['datasets'][name]={'counts':dict(counts),'candidate_count':len(catalog),'candidate_ids':[x['candidate_id'] for x in catalog],'workload_sha256':sha(path),'catalog_sha256':sha(out/(name+'-catalog.json'))};print(name,dict(counts),len(catalog),flush=True)
 report['seconds']=time.monotonic()-start;write(out/'input-summary.json',report)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--s1-config',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.archive,a.s1_config,a.out)
