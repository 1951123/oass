"""Derive S4 results only from new measurements; no historical outcome inputs."""
import argparse,csv,gzip,json,math,time
from pathlib import Path
import numpy as np
from common import write,rows,sha,digest
DATASETS=('census13','forest10','dmv11','power7')

def read(path):
 return json.loads(gzip.decompress(path.read_bytes()) if path.suffix=='.gz' else path.read_bytes())
def compressed(path,obj):
 path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(gzip.compress(json.dumps(obj,separators=(',',':'),allow_nan=False).encode(),mtime=0));assert path.stat().st_size<10_000_000

def metrics(est,truth):
 e=np.maximum(est,1.);t=np.maximum(truth,1.);loss=np.abs(np.log(e)-np.log(t));q=np.maximum(e/t,t/e)
 return {'n':len(t),'MALE':float(loss.mean()),'Q50':float(np.percentile(q,50,method='linear')),'Q95':float(np.percentile(q,95,method='linear')),'Q99':float(np.percentile(q,99,method='linear')),'Qmax':float(q.max())}
def distribution(values):
 x=np.asarray(values,dtype=float)
 return dict(zip(('min','median','p95','max'),map(float,np.percentile(x,[0,50,95,100],method='linear'))),mean=float(x.mean()),sd=float(x.std()))
def paired(a,b):
 a=np.asarray(a);b=np.asarray(b);delta=b-a
 return {'slots':len(a),'mean_A':float(a.mean()),'mean_B':float(b.mean()),'absolute_B_minus_A':float(delta.mean()),'relative_ratio_of_means':float(1-a.mean()/b.mean()) if b.mean()!=0 else None,'mean_slot_relative':float(np.mean(1-a/b)) if np.all(b!=0) else None,'A_win_tie_loss':[int((delta>0).sum()),int((delta==0).sum()),int((delta<0).sum())]}
def table(path,records):
 if not records:return
 with path.open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(records)

def encode_batch(values,dictionary):
 stack=np.ascontiguousarray(values);unique,inverse=np.unique(stack.reshape(-1,8).view('V64').ravel(),return_inverse=True)
 mapping=np.array([dictionary.setdefault(x.tobytes(),len(dictionary)) for x in unique],dtype=np.uint32)
 return mapping[inverse].reshape(stack.shape[:-1])

def collect(matrix,physical,coefficients,risks,out):
 started=time.monotonic();out.mkdir(parents=True,exist_ok=True);m=read(matrix);configs={};logical=[];sets=[];resources={};replay={};budget_changes=0;archive=[];dictionaries={};denominators={}
 compressed(out/'matrix.json.gz',m)
 for n in DATASETS:
  root=physical/n;complete=read(root/'summary.json');assert complete['status']=='COMPLETE'
  allconfs=sorted(read(root/'configurations.json'),key=lambda c:c['id']);assert len(allconfs)==complete['configs']
  truth=np.array([q['truth_rows'] for q in rows(coefficients/'inputs'/f'{n}-test.jsonl.gz')]);assert len(truth)==10000
  np.savez_compressed(out/(n+'-truth.npz'),truth=truth,source_indices=np.arange(10000))
  compressed(out/(n+'-context.json.gz'),read(root/'context.json'));compressed(out/(n+'-configurations.json.gz'),allconfs)
  compressed(out/(n+'-plans.json.gz'),[json.loads(l) for l in (root/'plans.jsonl').read_text().splitlines()])
  r=read(risks/(n+'.json'));compressed(out/(n+'-risks.json.gz'),r)
  coefsummary=read(coefficients/n/'summary.json');compressed(out/(n+'-coefficient-summary.json.gz'),coefsummary)
  compressed(out/(n+'-coefficient-binding.json.gz'),read(coefficients/n/'binding.json'))
  compressed(out/(n+'-coefficient-identity.json.gz'),read(coefficients/n/'identity.json'))
  data={};configmetrics={};group_counts={label:{'observations':0,'mismatches':0} for label in ('0','1','2+')};oidmaps=[];exploitation=0;shard=[];shardids=[];shardnames=[];dictionary={}
  for ci,c in enumerate(allconfs):
   directory=root/c['id'];done=read(directory/'done.json');assert done['observations']==10000 and done['order']==c['order']
   arrays=[]
   for chunk in range(10):
    file=directory/f'chunk-{chunk:02d}.npz';meta=read(directory/f'chunk-{chunk:02d}.json');assert sha(file)==meta['sha256']
    with np.load(file) as z:
     assert np.array_equal(z['source_indices'],np.arange(chunk*1000,(chunk+1)*1000));a=z['values'];arrays.append(a)
     for label,mask in [('0',a[:,6]==0),('1',a[:,6]==1),('2+',a[:,6]>=2)]:
      group_counts[label]['observations']+=int(mask.sum());group_counts[label]['mismatches']+=int((a[mask,0]!=a[mask,7]).sum())
    assert meta['deployment']['order']==c['order'] and meta['context_sha256']==done['context_sha256']
    oidmaps.append({'config':c['id'],'chunk':chunk,'objects':meta['deployment']['objects'],'context_sha256':meta['context_sha256']})
   a=np.concatenate(arrays);assert int((a[:,0]!=a[:,7]).sum())==done['mismatches'];exploitation+=done['exploitation_mismatches']
   data[c['id']]=a[:,[0,3]];met=metrics(a[:,0],truth);met.update(mean_natural_cost=float(a[:,2].mean()),seconds=done['seconds'],mismatches=done['mismatches'],exploitation_mismatches=done['exploitation_mismatches']);configmetrics[c['id']]=met
   shard.append(a);shardids.append(c['id'])
   if len(shard)==25 or ci==len(allconfs)-1:
    name=f'{n}-observations-{len(shardnames):03d}.npz';p=out/name
    # Column-major grouping improves compression; values are unrounded binary64.
    codes=encode_batch(np.stack(shard),dictionary)
    np.savez_compressed(p,codes=np.ascontiguousarray(codes.T),deployment_ids=np.array(shardids))
    assert p.stat().st_size<10_000_000;archive.append({'file':name,'sha256':sha(p),'bytes':p.stat().st_size,'configs':len(shardids)});shardnames.append(name);shard=[];shardids=[]
  vectors=np.frombuffer(b''.join(dictionary),dtype=np.float64).reshape(-1,8);dictionary_files=[]
  for begin in range(0,len(vectors),50000):
   file=out/f'{n}-dictionary-{begin//50000:03d}.npz';np.savez_compressed(file,values=vectors[begin:begin+50000]);assert file.stat().st_size<10_000_000
   dictionary_files.append({'file':file.name,'start':begin,'n':len(vectors[begin:begin+50000]),'sha256':sha(file),'bytes':file.stat().st_size})
  dictionaries[n]=dictionary_files
  compressed(out/(n+'-oid-bindings.json.gz'),oidmaps);compressed(out/(n+'-configuration-metrics.json.gz'),configmetrics)
  baseline=next(a for a in m['rq1_logical'] if a['dataset']==n and a['method']=='noext');base=data[baseline['deployment']]
  for a in m['rq1_logical']:
   if a['dataset']!=n:continue
   observed=data[a['deployment']];row={**a,**configmetrics[a['deployment']],'actual_count':len(a['selected_ids']),'changed_rows_vs_noext':int((observed[:,0]!=base[:,0]).sum()),'changed_plan_vs_noext':int((observed[:,1]!=base[:,1]).sum())};logical.append(row)
   if a['role']=='rq1_main':budget_changes+=row['changed_rows_vs_noext']
  ns=[s for s in m['rq2_sets'] if s['dataset']==n]
  for s in ns:
   selected=[o['deployment'] for o in s['orders'] if 'preselected' in o['roles']];assert len(selected)==len(s['preselected_orders'])
   sampled=[configmetrics[k]['MALE'] for k in selected];values=np.stack([data[k][:,0] for k in selected]);varies=int((values.min(axis=0)!=values.max(axis=0)).sum());losses=np.abs(np.log(np.maximum(values,1))-np.log(np.maximum(truth,1)));loss_range=np.ptp(losses,axis=0)
   tr=r['splits']['train']['sets'][s['id']];te=r['splits']['test']['sets'][s['id']]
   for field in ('minimum_order_ids','maximum_order_ids'):
    key=digest({'dataset':n,'context':m['contexts'][n],'order':te[field]});expected=te['minimum_sum' if field.startswith('minimum') else 'maximum_sum']/10000
    assert abs(configmetrics[key]['MALE']-expected)<1e-12,(n,s['id'],field)
   sets.append({'dataset':n,'set_id':s['id'],'k':s['k'],'logical_slots':s['logical_slots'],'sampling':s['sampling'],'preselected_orders':len(selected),'preselected_MALE':distribution(sampled),'preselected_rows_sensitive_queries':varies,'preselected_query_log_loss_range':distribution(loss_range),'conditional_query_log_loss_range':distribution(loss_range[loss_range>0]) if np.any(loss_range>0) else None,'required_orders':len(s['orders']),'train':tr,'test':te,'test_lower_relaxation_gap':(te['minimum_sum']-te['F_min'])/te['minimum_sum'] if te['minimum_sum'] else None,'test_upper_relaxation_gap':(te['F_max']-te['maximum_sum'])/te['maximum_sum'] if te['maximum_sum'] else None,'train_min_test_regret_MALE':(te['train_min_order_risk']-te['minimum_sum'])/10000,'train_max_test_regret_MALE':(te['maximum_sum']-te['train_max_order_risk'])/10000})
  for g in group_counts.values():g['exact_match_rate']=1-g['mismatches']/g['observations'] if g['observations'] else None
  replay[n]={'groups':group_counts,'observations':complete['observations'],'mismatches':complete['mismatches'],'exploitation_mismatches':exploitation,'status':'COMPLETE'}
  rq1ids={a['deployment'] for a in m['rq1_logical'] if a['dataset']==n};before={d['id'] for d in m['deployments'] if d['dataset']==n}
  denominators[n]={'rq1_logical':sum(a['dataset']==n for a in logical),'rq1_unique':len(rq1ids),'rq2_slots':sum(len(s['logical_slots']) for s in ns),'rq2_sets':len(ns),'rq2_preselected':sum(len(s['preselected_orders']) for s in ns),'rq2_required':sum(len(s['orders']) for s in ns),'new_extremum_deployments':len(set(data)-before),'combined_physical':len(data),'combined_physical_cells':len(data)*10000}
  resources[n]={'physical':complete,'coefficient':coefsummary,'risk_seconds':{sp:r['splits'][sp]['seconds'] for sp in ('train','test')}}
  configs[n]=configmetrics;print(n,'archived',len(allconfs),flush=True)
 byid={a['id']:a for a in logical};joint_pairs=[]
 for a in logical:
  if a['role']=='joint_diagnostic':
   base=byid[f"{a['dataset']}|joint_greedy|B{a['budget']}"];joint_pairs.append({'id':a['id'],'dataset':a['dataset'],'budget':a['budget'],'learned_MALE':base['MALE'],'alternative_MALE':a['MALE'],'alternative_minus_learned':a['MALE']-base['MALE'],'same_unordered_set':sorted(a['selected_ids'])==sorted(base['selected_ids'])});assert joint_pairs[-1]['same_unordered_set']
 slotset={slot:s for s in sets for slot in s['logical_slots']};comparisons={}
 for ma,mb in [('global_min','local_min'),('global_min','joint_greedy'),('global_min','nominal'),('global_max','local_max'),('global_max','nominal')]:
  for measure in ('deployed','canonical','uniform','shared_worst'):
   av=[];bv=[];slots=[]
   for n in DATASETS:
    for b in (5,8):
     aid=f'{n}|{ma}|B{b}';bid=f'{n}|{mb}|B{b}'
     def val(id):
      if measure=='deployed':return byid[id]['MALE']
      key={'canonical':'Z_canonical','uniform':'uniform_mean_sum','shared_worst':'maximum_sum'}[measure];return slotset[id]['test'][key]/10000
     av.append(val(aid));bv.append(val(bid));slots.append({'dataset':n,'budget':b,'A':av[-1],'B':bv[-1]})
   comparisons[f'{ma}_vs_{mb}|{measure}']={**paired(av,bv),'per_slot':slots}
 summary={'stage':'S4','status':'COMPLETE','matrix_sha256':sha(matrix),'matrix_counts':m['counts'],'denominators':denominators,'rq1_budget_changed_rows':{'changed':budget_changes,'denominator':2560000,'unit':'logical dataset/method/budget occurrence; duplicated physical deployments retain separate logical arms'},'rq1':logical,'rq2':sets,'comparisons':comparisons,'joint_same_set_diagnostics':joint_pairs,'replay':replay,'resources':resources,'observation_archive':archive,'observation_dictionary':dictionaries,'array_columns':['physical_Plan_Rows','startup_cost','natural_total_cost','physical_plan_dictionary_id','physical_nrows_preclamp','physical_selectivity','actual_mcv_matching_size','offline_Replay_Plan_Rows'],'encoding':'lossless exact-binary64 8-tuple dictionary; codes[source_occurrence,configuration]; no measurement deduplication' ,'historical_outcomes_read':False,'summary_seconds':time.monotonic()-started}
 write(out/'summary.json',summary)
 table(out/'rq1-all-arms.csv',[{k:a[k] for k in ('id','dataset','method','budget','role','actual_count','n','MALE','Q50','Q95','Q99','Qmax','changed_rows_vs_noext','changed_plan_vs_noext')} for a in logical])
 table(out/'rq1-b5-b8.csv',[{k:a[k] for k in ('dataset','method','budget','actual_count','MALE','Q50','Q95','Q99','Qmax')} for a in logical if a['role']=='rq1_main' and a['budget'] in (5,8)])
 table(out/'rq2-risks.csv',[{'dataset':s['dataset'],'set_id':s['set_id'],'k':s['k'],'split':split,**{k:v[k]/v['n'] for k in ('F_min','minimum_sum','Z_canonical','uniform_mean_sum','maximum_sum','F_max')},'conflict_pairs':v['conflict_pair_count'],'orientations':v['orientation_representatives'],'weight_sum':v['linear_extension_weight_sum'],'permutations':v['permutation_count']} for s in sets for split,v in [('train',s['train']),('test',s['test'])]])
 table(out/'eight-slot-comparisons.csv',[{'comparison':k,**{a:v[a] for a in ('mean_A','mean_B','absolute_B_minus_A','relative_ratio_of_means','mean_slot_relative')},'A_win_tie_loss':str(v['A_win_tie_loss'])} for k,v in comparisons.items()])
 return summary
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for k in ('matrix','physical','coefficients','risks','out'):p.add_argument('--'+k,type=Path,required=True)
 a=p.parse_args();collect(a.matrix,a.physical,a.coefficients,a.risks,a.out)
