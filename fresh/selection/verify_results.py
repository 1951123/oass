"""Independent frozen-result check: direct occurrence replay, no selection functions."""
import argparse,gzip,itertools,json,math,time
from pathlib import Path
import numpy as np
from common import sha,write
from data import Data

def direct_priority(data,order):
 # Select per occurrence without graph masks or the optimization loss tables.
 used=np.zeros((len(data.truth),max(max(e) for e in data.endpoint_indices)+1),dtype=bool)
 accepted=np.zeros_like(data.eligible)
 for cid in order:
  j=data.index[cid];a,b=data.endpoint_indices[j]
  take=data.eligible[:,j]&~used[:,a]&~used[:,b];accepted[:,j]=take;used[take,a]=True;used[take,b]=True
 remaining=data.base_sel.copy();product=np.ones(len(data.truth))
 for j in range(len(data.ids)):
  take=accepted[:,j];remaining[take]/=data.simple[take,j];product[take]*=data.stat[take,j]
 raw=data.rel_tuples*(product*remaining)
 raw[~accepted.any(axis=1)]=data.baseline_raw[~accepted.any(axis=1)]
 loss=np.abs(np.log(np.minimum(np.maximum(np.rint(raw),1.),1e100))-np.log(np.maximum(data.truth,1)))
 return math.fsum(map(float,loss))

def verify(evidence,s2,out):
 frozen=json.loads((evidence/'primary-freeze.json').read_text());result={}
 for dataset in frozen['datasets']:
  started=time.monotonic();p=evidence/(dataset+'.json.gz');assert sha(p)==frozen['files'][p.name]
  r=json.loads(gzip.decompress(p.read_bytes()));d=Data(s2,dataset);differences=[];orders={}
  def check(order,value):
   key=tuple(order)
   if key not in orders:orders[key]=direct_priority(d,order)
   error=orders[key]-value;differences.append(error);assert abs(error)<=1e-9,(dataset,order,value,orders[key])
  for budgets in r['metrics']['by_arm'].values():
   for a in budgets.values():check(a['deployed_order_ids'],a['deployed_train_mae_sum'])
  for a in r['joint_diagnostic_arms']:check(a['deployment_order_ids'],a['train_mae_sum'])
  for s in r['metrics']['by_selected_ids'].values():
   check(s['deployment_canonical_ids'],s['z_canonical_sum'])
   check(s['shared_minimum_order_ids'],s['g_min_sum']);check(s['shared_maximum_order_ids'],s['g_max_sum'])
   assert s['f_min_sum']<=s['g_min_sum']+1e-9<=s['z_canonical_sum']+2e-9
   assert s['z_canonical_sum']<=s['g_max_sum']+1e-9<=s['f_max_sum']+2e-9
  result[dataset]={'main_arms':64,'diagnostic_arms':16,'independent_unique_priority_replays':len(orders),
    'max_absolute_aggregation_difference':max(map(abs,differences)),'reporting_tolerance':1e-9,'seconds':time.monotonic()-started,'status':'PASS'}
  print(dataset,result[dataset],flush=True)
 write(out,{'primary_freeze_sha256':sha(evidence/'primary-freeze.json'),'method':'direct per-occurrence greedy acceptance and binary64 replay; fsum occurrences rather than grouped table sums','datasets':result})
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--evidence',type=Path,required=True);p.add_argument('--s2-run',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();verify(a.evidence,a.s2_run,a.out)
