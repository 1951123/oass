"""Independent full-permutation check of small-set Test risks, including complete witnesses."""
import argparse,itertools,json,math,time
from pathlib import Path
import numpy as np
from common import write
from data import Data

def occurrence_loss(data,order):
 occupied=np.zeros((len(data.truth),max(max(e) for e in data.endpoint_indices)+1),bool);take=np.zeros_like(data.eligible)
 for cid in order:
  j=data.index[cid];u,v=data.endpoint_indices[j];yes=data.eligible[:,j]&~occupied[:,u]&~occupied[:,v];take[:,j]=yes;occupied[yes,u]=occupied[yes,v]=True
 rem=data.base_sel.copy();prod=np.ones(len(data.truth))
 for j in range(len(data.ids)):
  yes=take[:,j];rem[yes]/=data.simple[yes,j];prod[yes]*=data.stat[yes,j]
 raw=data.rel_tuples*(prod*rem);raw[~take.any(axis=1)]=data.baseline_raw[~take.any(axis=1)]
 return float(np.abs(np.log(np.maximum(np.minimum(np.rint(raw),1e100),1))-np.log(np.maximum(data.truth,1))).sum())
def run(matrix,coefficients,risks,out):
 m=json.loads(matrix.read_text());result={}
 for n in ('census13','forest10','dmv11','power7'):
  started=time.monotonic();d=Data(coefficients,n,'test');r=json.loads((risks/(n+'.json')).read_text());records=[]
  for s in m['rq2_sets']:
   if s['dataset']!=n or s['k']>5:continue
   vals=[(occurrence_loss(d,o),list(o)) for o in itertools.permutations(s['members'])];low=min(x for x,o in vals);high=max(x for x,o in vals);mean=math.fsum(x for x,o in vals)/len(vals);want=r['splits']['test']['sets'][s['id']]
   errors={k:abs(a-want[k]) for k,a in [('minimum_sum',low),('maximum_sum',high),('uniform_mean_sum',mean)]};assert max(errors.values())<1e-9
   # Aggregation order can differ below reporting tolerance, never alter selection ties.
   minw=occurrence_loss(d,want['minimum_order_ids']);maxw=occurrence_loss(d,want['maximum_order_ids']);assert abs(minw-low)<1e-9 and abs(maxw-high)<1e-9
   records.append({'set_id':s['id'],'permutations':len(vals),'absolute_aggregation_differences':errors,'witness_losses':[minw,maxw]})
  result[n]={'status':'PASS','sets':len(records),'permutations':sum(v['permutations'] for v in records),'records':records,'seconds':time.monotonic()-started};print(n,result[n]['sets'],result[n]['permutations'],flush=True)
 write(out,{'method':'full permutations, direct per-occurrence greedy acceptance; no orientation grouping or scorer loss tables; binary64 aggregation tolerance 1e-9','datasets':result})
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for k in ('matrix','coefficients','risks','out'):p.add_argument('--'+k,type=Path,required=True)
 a=p.parse_args();run(a.matrix,a.coefficients,a.risks,a.out)
