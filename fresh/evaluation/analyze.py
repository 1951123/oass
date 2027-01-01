"""Exact fixed-set Train/Test risks and separate post-Test witness deployments."""
import argparse,json,math,time
from pathlib import Path
from common import write,digest,sha
from data import Data
from graphs import iter_maximal_matchings
from model import Stage2Scorer
from risk import exact_order_stats

def run(matrix,train,test,dataset,out):
 m=json.loads(matrix.read_text());selected=[r for r in m['rq2_sets'] if r['dataset']==dataset];result={'dataset':dataset,'matrix_sha256':sha(matrix),'splits':{}}
 for split,root in [('train',train),('test',test)]:
  started=time.monotonic();data=Data(root,dataset,split);scorer=Stage2Scorer(data,iter_maximal_matchings);output={}
  for row in selected:
   ids=row['members'];indices=tuple(data.index[c] for c in ids);details=scorer.fixed(indices);order=exact_order_stats(data,scorer,indices,details)
   z=scorer.score(indices,'priority',indices)[0];lo=details['f_min'];hi=details['f_max']
   assert lo<=order['minimum_sum']+1e-8 and order['minimum_sum']<=z+1e-8 and z<=order['maximum_sum']+1e-8 and order['maximum_sum']<=hi+1e-8
   deployments={a['id']:scorer.score(indices,'priority',tuple(data.index[c] for c in a['order']))[0] for a in m['rq1_logical'] if a['id'] in row['logical_slots']}
   # Train witness evaluated on Test, frozen using Train only.
   train_order=order['minimum_order_ids'] if split=='train' else result['splits']['train']['sets'][row['id']]['minimum_order_ids']
   train_worst=order['maximum_order_ids'] if split=='train' else result['splits']['train']['sets'][row['id']]['maximum_order_ids']
   output[row['id']]={'members':ids,'n':len(data.truth),'F_min':lo,'Z_canonical':z,'F_max':hi,**order,'deployed_risks':deployments,'train_min_order_risk':scorer.score(indices,'priority',tuple(data.index[c] for c in train_order))[0],'train_max_order_risk':scorer.score(indices,'priority',tuple(data.index[c] for c in train_worst))[0],
      'ambiguous_occurrences':sum(details['group_sizes'][mask] for mask,n in details['group_matching_counts'].items() if n>1)}
   scorer.keep(());print(dataset,split,row['id'][:16],'done',flush=True)
  result['splits'][split]={'sets':output,'seconds':time.monotonic()-started,'coefficient_input':data.provenance}
 result['extra_orders']=[]
 for r in selected:
  d=result['splits']['test']['sets'][r['id']]
  for label in ('minimum_order_ids','maximum_order_ids'):
   order=d[label];key=digest({'dataset':dataset,'context':m['contexts'][dataset],'order':order})
   result['extra_orders'].append({'set_id':r['id'],'order':order,'role':'test_'+label,'deployment':key})
 out.mkdir(parents=True,exist_ok=True);write(out/(dataset+'.json'),result)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--matrix',type=Path,required=True);p.add_argument('--train',type=Path,required=True);p.add_argument('--test',type=Path,required=True);p.add_argument('--dataset',required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.matrix,a.train,a.test,a.dataset,a.out)
