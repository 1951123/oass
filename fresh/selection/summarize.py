"""Summarize this primary freeze; history/diagnostic/verification are explicit optional inputs."""
import argparse,csv,gzip,json
from pathlib import Path
from common import sha,write

def read(p):return json.loads(gzip.decompress(p.read_bytes())) if p.suffix=='.gz' else json.loads(p.read_text())
def summarize(evidence,out,history=None,diagnostic=None,verification=None):
 frozen=read(evidence/'primary-freeze.json');datasets={};arms=[];checks=0
 for name,meta in frozen['datasets'].items():
  p=evidence/(name+'.json.gz');assert sha(p)==frozen['files'][p.name];r=read(p)
  assert 'diagnostic_only_relation_override' not in r['input']['s2'] and r['completed']
  for method,bs in r['metrics']['by_arm'].items():
   for b,a in bs.items():arms.append({'dataset':name,'method':method,'budget':int(b),**a})
  datasets[name]={'arms':sum(len(b) for b in r['metrics']['by_arm'].values()),'diagnostics':len(r['joint_diagnostic_arms']),'unique_sets':r['metrics']['unique_frozen_sets'],'sessions':r['sessions'],'input':r['input']}
  checks+=len(r['small_set_full_permutation_crosscheck'])
 result={'primary_freeze_sha256':sha(evidence/'primary-freeze.json'),'datasets':datasets,'main_arms':len(arms),'diagnostic_arms':sum(d['diagnostics'] for d in datasets.values()),'unique_sets':sum(d['unique_sets'] for d in datasets.values()),'small_set_checks':checks}
 for label,path in [('historical_comparison',history),('relation_diagnostic',diagnostic),('independent_verification',verification)]:
  if path is None:result[label]={'status':'not_provided'};continue
  value=read(path);assert value['primary_freeze_sha256']==result['primary_freeze_sha256'],'optional evidence belongs to another primary freeze'
  result[label]={'status':'provided','sha256':sha(path),'result':value}
 out.mkdir(parents=True,exist_ok=True);write(out/'summary.json',result)
 with (out/'selections.csv').open('w',newline='') as f:
  fields=list(arms[0]);w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
  for a in arms:w.writerow({k:json.dumps(v) if isinstance(v,list) else v for k,v in a.items()})
 lines=['# S3 run summary','',f"Primary arms: {len(arms)}; diagnostics: {result['diagnostic_arms']}; unique sets: {result['unique_sets']}; small-set permutation checks: {checks}.",'','| Dataset | Arms | Diagnostics | Unique sets |','|---|---:|---:|---:|']
 for n,d in datasets.items():lines.append(f"| {n} | {d['arms']} | {d['diagnostics']} | {d['unique_sets']} |")
 for label in ('historical_comparison','relation_diagnostic','independent_verification'):
  lines+=['',label+': '+result[label]['status']+'.']
 if history:lines+=['',json.dumps(result['historical_comparison']['result']['datasets'],indent=2)]
 (out/'results.md').write_text('\n'.join(lines)+'\n');return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--evidence',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--history',type=Path);p.add_argument('--diagnostic',type=Path);p.add_argument('--verification',type=Path);a=p.parse_args();print(summarize(a.evidence,a.out,a.history,a.diagnostic,a.verification)['main_arms'])
