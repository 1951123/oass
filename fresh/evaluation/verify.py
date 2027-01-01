"""Independent arithmetic check from retained measurements; no collection/scoring imports."""
import argparse,gzip,hashlib,json,math,time
from pathlib import Path
import numpy as np

def load(p):return json.loads(gzip.decompress(p.read_bytes()) if p.suffix=='.gz' else p.read_bytes())
def percentile(x,q):
 v=sorted(map(float,x));p=(len(v)-1)*q;lo=int(math.floor(p));hi=int(math.ceil(p));return v[lo]+(p-lo)*(v[hi]-v[lo])
def verify(evidence,out):
 start=time.monotonic();s=load(evidence/'summary.json');metrics={};counts={};max_error=0.;replay={};mismatch=0
 for n in ('census13','forest10','dmv11','power7'):
  with np.load(evidence/(n+'-truth.npz')) as z:t=z['truth']
  vectors=[]
  for item in s['observation_dictionary'][n]:
   path=evidence/item['file'];assert hashlib.sha256(path.read_bytes()).hexdigest()==item['sha256'];vectors.append(np.load(path)['values'])
  dictionary=np.concatenate(vectors)
  reference=load(evidence/(n+'-configuration-metrics.json.gz'));configs=load(evidence/(n+'-configurations.json.gz'));ctx=load(evidence/(n+'-context.json.gz'));bindings=load(evidence/(n+'-oid-bindings.json.gz'));byid={c['id']:c for c in configs};seen=set();count=0;rep={k:[0,0] for k in ('0','1','2+')}
  assert len(bindings)==len(configs)*10
  for b in bindings:
   order=byid[b['config']]['order'];assert order==[x['candidate_id'] for x in b['objects']];oids=[x['oid'] for x in b['objects']];assert oids==sorted(oids) and len(set(oids))==len(oids)
  for arch in s['observation_archive']:
   if not arch['file'].startswith(n+'-'):continue
   path=evidence/arch['file'];assert hashlib.sha256(path.read_bytes()).hexdigest()==arch['sha256']
   with np.load(path) as z:
    codes=z['codes'];ids=z['deployment_ids'];assert codes.shape==(10000,len(ids))
    for j,id in enumerate(ids):
     id=str(id);assert id not in seen;seen.add(id);a=dictionary[codes[:,j]].T;ma=math.fsum(abs(math.log(max(float(e),1))-math.log(max(float(v),1))) for e,v in zip(a[0],t))/10000
     q=np.maximum(np.maximum(a[0],1)/np.maximum(t,1),np.maximum(t,1)/np.maximum(a[0],1))
     wanted=reference[id];err=abs(ma-wanted['MALE']);max_error=max(max_error,err);assert err<1e-12
     for key,pct in [('Q50',.5),('Q95',.95),('Q99',.99),('Qmax',1)]:assert math.isclose(percentile(q,pct),wanted[key],rel_tol=1e-12,abs_tol=1e-12)
     metrics[id]=ma;count+=10000;mismatch+=int((a[0]!=a[7]).sum())
     for key,mask in [('0',a[6]==0),('1',a[6]==1),('2+',a[6]>=2)]:rep[key][0]+=int(mask.sum());rep[key][1]+=int((a[0][mask]!=a[7][mask]).sum())
  assert seen==set(reference)==set(byid);assert count==s['denominators'][n]['combined_physical_cells'];counts[n]=count
  for key,(num,bad) in rep.items():assert num==s['replay'][n]['groups'][key]['observations'] and bad==s['replay'][n]['groups'][key]['mismatches']
  replay[n]=rep
 for a in s['rq1']:assert abs(metrics[a['deployment']]-a['MALE'])<1e-12
 for row in s['rq2']:
  for split in ('train','test'):
   r=row[split];assert r['linear_extension_weight_sum']==math.factorial(row['k']);assert r['F_min']<=r['minimum_sum']+1e-8<=r['Z_canonical']+2e-8<=r['maximum_sum']+3e-8<=r['F_max']+4e-8
 for key,c in s['comparisons'].items():
  slots=c['per_slot'];a=[x['A'] for x in slots];b=[x['B'] for x in slots];am=math.fsum(a)/8;bm=math.fsum(b)/8
  assert math.isclose(c['absolute_B_minus_A'],bm-am,abs_tol=1e-12)
  assert math.isclose(c['relative_ratio_of_means'],1-am/bm,abs_tol=1e-12)
  assert math.isclose(c['mean_slot_relative'],math.fsum(1-x/y for x,y in zip(a,b))/8,abs_tol=1e-12)
  assert c['A_win_tie_loss']==[sum(x<y for x,y in zip(a,b)),sum(x==y for x,y in zip(a,b)),sum(x>y for x,y in zip(a,b))]
 result={'status':'PASS','independent_method':'scalar math.log/math.fsum and manually interpolated percentiles from retained binary64 observations; no summarizer imports','physical_cells':counts,'replay_groups':replay,'mismatches':mismatch,'max_MALE_aggregation_difference':max_error,'seconds':time.monotonic()-start}
 out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--evidence',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();verify(a.evidence,a.out)
