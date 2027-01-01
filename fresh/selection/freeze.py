"""Freeze fresh S3 results before any historical result is opened."""
import argparse,datetime,gzip,json,shutil
from pathlib import Path
from common import sha,write
DATASETS=('census13','forest10','dmv11','power7')
METHODS=('cords','statadvisor','joint_greedy','nominal','local_min','global_min','global_max','local_max')

def freeze(run,out):
 assert not (out/'primary-freeze.json').exists(),'primary freeze already exists; never overwrite'
 out.mkdir(parents=True,exist_ok=True);datasets={};files={}
 for name in DATASETS:
  path=run/(name+'.json');r=json.loads(path.read_text());assert 'diagnostic_only_relation_override' not in r['input']['s2'], 'diagnostic input cannot become a primary freeze';assert r['completed'] and set(r['selections'])==set(METHODS)
  assert r['input']['s2']['occurrences']==100000 and len(r['joint_diagnostic_arms'])==16
  for m in METHODS:
   assert set(r['selections'][m])=={str(b) for b in range(1,9)}
   for b,a in r['metrics']['by_arm'][m].items():
    assert len(a['selected_ids'])==a['actual_k']<=int(b)
    assert sorted(a['deployed_order_ids'])==sorted(a['insertion_order'])==a['selected_ids']
    assert a['deployed_train_mae_sum']/100000==a['deployed_train_mae_mean']
  for s in r['metrics']['by_selected_ids'].values():assert all(s['inequality_checks'].values())
  assert all(s['values_and_lexicographic_witnesses_equal'] for s in r['small_set_full_permutation_crosscheck'])
  data=json.dumps(r,separators=(',',':'),allow_nan=False).encode()
  dst=out/(name+'.json.gz');dst.write_bytes(gzip.compress(data,mtime=0));files[dst.name]=sha(dst)
  datasets[name]={'input':r['input'],'source':r['source'],'methods':len(r['selections']),'budget_arms':64,'diagnostic_arms':16,'unique_sets':r['metrics']['unique_frozen_sets'],'permutation_checked_sets':len(r['small_set_full_permutation_crosscheck']),'sessions':r['sessions'],'method_timing':r['method_timing']}
 manifest={'stage':'S3','status':'PRIMARY_FROZEN_BEFORE_HISTORY_COMPARISON','created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'budget_arms':256,'diagnostic_arms':64,'datasets':datasets,'files':files,'historical_scores_sets_orders_read':False,'train_only':True}
 write(out/'primary-freeze.json',manifest);return manifest
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();print(freeze(a.run,a.out)['status'])
