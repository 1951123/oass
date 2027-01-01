"""Freeze all S4 prospective priorities from S3 primary only, before reading Test."""
import argparse,datetime,gzip,itertools,json,platform,random
from pathlib import Path
from common import sha,digest,write
DATASETS=('census13','forest10','dmv11','power7')
def load_primary(source):
 f=json.loads((source/'primary-freeze.json').read_text());result={}
 for name in DATASETS:
  p=source/(name+'.json.gz');assert sha(p)==f['files'][p.name]
  r=json.loads(gzip.decompress(p.read_bytes()));assert r['completed'] and 'diagnostic_only_relation_override' not in r['input']['s2'],'diagnostic data not allowed'
  result[name]=r
 return f,result

def freeze(source,s2,s1,out):
 assert not out.exists(),'never overwrite frozen matrix';assert platform.python_version()=='3.12.3'
 f,data=load_primary(source);logical=[];deployments={};sets={};contexts={}
 def dep(n,order):
  key=digest({'dataset':n,'context':contexts[n],'order':order})
  deployments.setdefault(key,{'id':key,'dataset':n,'order':list(order),'rq1_arms':[],'rq2_roles':{}});return key
 for n in DATASETS:
  b=json.loads((s2/n/'binding.json').read_text());prep=json.loads((s1/'database/preparation.json').read_text())
  contexts[n]={'s2_binding_sha256':digest(b),'binary_sha256':b['postgres_binary_sha256'],'relation_oid':b['relation_oid'],'reltuples':b['rel_tuples'],'relpages':b['rel_pages'],'ordinary_sha256':b['ordinary_sha256'],'sample':prep['samples'][n],'target':100,'indexes':[],'whatif':'off','parallel':0}
  r=data[n]
  identity=json.loads((s2/n/'identity.json').read_text())
  assert r['input']['s2']['s2_identity']==identity,'S3 primary does not name this S2 store'
  assert identity['binding_sha256']==digest(b),'S2 binding identity mismatch'
  for method,budgets in r['metrics']['by_arm'].items():
   for bs,a in budgets.items():
    arm={'id':f'{n}|{method}|B{bs}','dataset':n,'method':method,'budget':int(bs),'selected_ids':a['selected_ids'],'order':a['deployed_order_ids'],'role':'rq1_main','deployment':dep(n,a['deployed_order_ids'])};logical.append(arm)
    if int(bs) in (5,8):
     sk=(n,a['set_id']);row=sets.setdefault(sk,{'id':a['set_id'],'dataset':n,'members':a['selected_ids'],'logical_slots':[],'actual_orders':[]});row['logical_slots'].append(arm['id']);row['actual_orders'].append(a['deployed_order_ids'])
  catalog=json.loads((s2/'inputs'/f'{n}-catalog.json').read_text());ids=sorted(c['candidate_id'] for c in catalog)
  for label,order in [('noext',[]),('all',ids)]:logical.append({'id':f'{n}|{label}','dataset':n,'method':label,'budget':None,'selected_ids':order,'order':order,'role':'rq1_reference','deployment':dep(n,order)})
  for a in r['joint_diagnostic_arms']:
   order=a['deployment_order_ids'];logical.append({'id':f"{n}|joint_greedy|B{a['budget']}|{a['priority_rule']}",'dataset':n,'method':'joint_greedy','budget':a['budget'],'selected_ids':a['selected_ids'],'order':order,'role':'joint_diagnostic','deployment':dep(n,order)})
 for a in logical:deployments[a['deployment']]['rq1_arms'].append(a['id'])
 rq1_count=len(deployments);rng=random.Random(6132026);rq2=[]
 for sk,row in sorted(sets.items()):
  members=row['members'];k=len(members);all_orders=list(itertools.permutations(members));chosen=all_orders if k<=5 else rng.sample(all_orders,100);orders={tuple(o):{'preselected'} for o in chosen}
  for role,order in [('canonical',members),('reverse',list(reversed(members)))]:orders.setdefault(tuple(order),set()).add(role)
  for order in row['actual_orders']:orders.setdefault(tuple(order),set()).add('actual_deployment')
  rec={k:v for k,v in row.items() if k!='actual_orders'};rec.update(k=k,sampling='complete_factorial' if k<=5 else 'uniform_without_replacement',preselected_orders=[list(o) for o in chosen],orders=[])
  for order,roles in sorted(orders.items()):
   key=dep(row['dataset'],list(order));deployments[key]['rq2_roles'][row['id']]=sorted(roles);rec['orders'].append({'order':list(order),'roles':sorted(roles),'deployment':key})
  rq2.append(rec)
 result={'stage':'S4','created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'primary_freeze_sha256':sha(source/'primary-freeze.json'),'primary_files':f['files'],'test_opened_before_freeze':False,'python':platform.python_version(),'seed':6132026,'set_iteration':'sorted(dataset,new S3 set_id); member stable-ID order','contexts':contexts,'rq1_logical':logical,'rq2_sets':rq2,'deployments':list(deployments.values()),'counts':{'rq1_logical':len(logical),'rq1_unique_deployments':rq1_count,'rq2_logical_slots':sum(len(r['logical_slots']) for r in rq2),'rq2_unique_sets':len(rq2),'preselected_orders':sum(len(r['preselected_orders']) for r in rq2),'rq2_required_orders':sum(len(r['orders']) for r in rq2),'combined_unique_deployments_before_test_extrema':len(deployments)}}
 write(out,result);return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--primary',type=Path,required=True);p.add_argument('--s2',type=Path,required=True);p.add_argument('--s1',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();print(freeze(a.primary,a.s2,a.s1,a.out)['counts'])
