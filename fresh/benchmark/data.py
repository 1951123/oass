"""Read only fresh S2 coefficients and S1 recovered sample; no historic imports."""
import collections,gzip,json,time
from types import SimpleNamespace
import numpy as np
from common import rows,sha,digest

class Data:
 def __init__(self,run,dataset):
  started=time.monotonic();self.dataset=dataset
  root=run/dataset;identity=json.loads((root/'identity.json').read_text());binding=json.loads((root/'binding.json').read_text())
  workload=run/'inputs'/f'{dataset}-train.jsonl.gz';catalog=run/'inputs'/f'{dataset}-catalog.json'
  assert sha(workload)==identity['workload_sha256'] and sha(catalog)==identity['catalog_sha256']
  assert digest(binding)==identity['binding_sha256']
  self.catalog=json.loads(catalog.read_text());self.ids=tuple(sorted(c['candidate_id'] for c in self.catalog));self.index={c:i for i,c in enumerate(self.ids)}
  self.endpoints={c['candidate_id']:tuple(c['columns']) for c in self.catalog}
  columns=sorted({v for e in self.endpoints.values() for v in e});self.endpoint_indices=[tuple(columns.index(c) for c in self.endpoints[cid]) for cid in self.ids]
  n=identity['limit'];assert n==100000 and len(self.index)==len(self.catalog)
  self.truth=np.empty(n,dtype=np.int64);self.base_sel=np.empty(n);self.rel_tuples=np.empty(n);self.baseline_raw=np.empty(n)
  self.eligible=np.zeros((n,len(self.ids)),dtype=bool);self.simple=np.full((n,len(self.ids)),np.nan);self.stat=np.full_like(self.simple,np.nan)
  self.query_ids=[];counts=collections.Counter();inputs=iter(rows(workload));payload={x['candidate_id']:x['payload'] for x in binding['candidates']};i=0;chunks=[]
  expected_chunks=n//identity['chunk_size'];assert len(list(root.glob('chunk-*-done.json')))==expected_chunks
  for chunk in range(expected_chunks):
   stem=f'chunk-{chunk:04d}';done=json.loads((root/(stem+'-done.json')).read_text());path=root/(stem+'-coefficients.jsonl.gz')
   assert sha(path)==done['coefficients_sha256'] and sha(root/(stem+'-raw.jsonl.gz'))==done['raw_sha256']
   before=i
   for r in rows(path):
    q=next(inputs);assert q['source_index']==i and q['query_id']==r['query_id']==f'arecel:{dataset}:train:{i:06d}'
    assert q['sql_sha256']==r['sql_sha256'] and q['truth_rows']==r['truth_rows'] and q['groups']==r['groups'] and q['weight']==1
    assert set(r['eligibility'])==set(self.ids)
    eligible={cid for cid,state in r['eligibility'].items() if state=='verified_eligible'}
    assert set(r['singleton'])==eligible
    for cid,state in r['eligibility'].items():
     matched=all(c in r['groups'] for c in self.endpoints[cid])
     expected='endpoint_not_predicated' if not matched else 'verified_eligible' if payload[cid] else 'no_materialized_mcv_payload'
     assert state==expected,(r['query_id'],cid,state,expected)
     counts[state]+=1
    b=r['baseline'];self.truth[i]=r['truth_rows'];self.base_sel[i]=b['selectivity'];self.rel_tuples[i]=b['rel_tuples'];self.baseline_raw[i]=b['raw_rows']
    assert b['raw_rows']==b['rel_tuples']*b['selectivity']
    counts['baseline_raw_zero']+=b['raw_rows']==0
    for cid,v in r['singleton'].items():
     j=self.index[cid];assert np.isfinite(v['simple_sel']) and v['simple_sel']>0 and np.isfinite(v['stat_sel']) and v['stat_sel']>=0
     self.eligible[i,j]=True;self.simple[i,j]=v['simple_sel'];self.stat[i,j]=v['stat_sel'];counts['singleton_raw_zero']+=v['raw_rows']==0
    self.query_ids.append(r['query_id']);i+=1
   assert i-before==done['counts']['occurrences'];chunks.append(done['coefficients_sha256'])
  assert i==n and next(inputs,None) is None and len(set(self.query_ids))==n
  assert np.all(self.rel_tuples==binding['rel_tuples'])
  if dataset=='dmv11':assert np.all(self.rel_tuples==11591540)
  self.provenance={'s2_identity':identity,'chunks_sha256':digest(chunks),'counts':dict(counts),'occurrences':n,'candidate_count':len(self.ids),'no_payload_objects':sum(not v for v in payload.values()),'relation_rows':sorted(set(self.rel_tuples.tolist())),'load_seconds':time.monotonic()-started}

 def loss_vector(self,rows,matching):
  if not matching:raw=self.baseline_raw[rows]
  else:
   remaining=self.base_sel[rows].copy();product=np.ones(len(rows),dtype=np.float64)
   for index in sorted(matching,key=lambda i:self.ids[i]):
    remaining/=self.simple[rows,index];product*=self.stat[rows,index]
   raw=self.rel_tuples[rows]*(product*remaining)
  if np.any(np.isnan(raw)) or np.any(raw<0):raise ValueError('invalid estimate')
  plan_rows=np.minimum(np.maximum(np.rint(raw),1.),1e100)
  return np.abs(np.log(plan_rows)-np.log(np.maximum(self.truth[rows],1)))

 def historical_dmv_segments(self):
  assert self.dataset=='dmv11'
  self.rel_tuples[11849:]=11591877
  self.baseline_raw=self.rel_tuples*self.base_sel
  self.provenance['diagnostic_only_relation_override']={'first_11849':11591540,'remaining_88151':11591877}

def load_sample(s1,spec_path,dataset):
 specs=json.loads(spec_path.read_text())['datasets'][dataset];recovery=json.loads((s1/'recovered/recovery.json').read_text())
 path=s1/'recovered'/f'{dataset}-rows.json.gz'
 with gzip.open(path,'rt') as f:values=json.load(f)
 def key(row):return tuple(('null',) if v is None else ('float8',v.hex()) if isinstance(v,float) else (type(v).__name__,v) for v in row)
 identity=recovery['samples'][dataset];assert digest([key(row) for row in values])==identity['ordered_typed_sha256'] and len(values)==identity['rows']
 sample=SimpleNamespace(columns=[c for c,t in specs['columns']],rows=values)
 numeric={c for c,t in specs['columns'] if any(token in t.upper() for token in ('INT','REAL','DOUBLE','NUMERIC','DECIMAL'))}
 return sample,numeric,{**identity,'source_archive_sha256':recovery['source_archive_sha256'],'compressed_sha256':sha(path)}
