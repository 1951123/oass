"""Lossless raw-response shards for this experiment; never archive PGDATA/binaries."""
import argparse,collections,shutil
from common import *

def shard(source,stem,size=10000):
 out=None;n=0;written=set()
 try:
  for i,x in enumerate(rows(source)):
   if i%size==0:
    if out:out.close()
    path=ROOT/'evidence'/f'{stem}-{i//size:03}.jsonl.gz';written.add(path)
    out=gzip.open(path,'wt',compresslevel=6)
   emit(out,x);n+=1
 finally:
  if out:out.close()
 for old in (ROOT/'evidence').glob(stem+'-[0-9]*.jsonl.gz'):
  if old not in written:old.unlink()
 return n

def main():
 a=argparse.ArgumentParser();a.add_argument('--runtime',type=Path,required=True);a.add_argument('--stage',choices=['train','pre-timing','complete'],default='complete');o=a.parse_args();r=o.runtime/'runs';counts={}
 shutil.copy2(r/'train-v1/certification.json',ROOT/'evidence/train-certification.json')
 # Unique SQLs/occurrence multiplicities are already frozen; preserve actual raw responses.
 if o.stage=='train':
  for src in sorted((r/'train-v1').glob('*.jsonl')):counts['train-'+src.stem]=shard(src,'train-'+src.stem)
 else:counts.update(json.loads((ROOT/'evidence/archived-record-counts-train.json').read_text()))
 if o.stage=='pre-timing':
  for arm in protocol()['orders']:counts['natural-'+arm]=shard(r/f'natural-{arm}.jsonl','natural-'+arm)
  counts['test-local-truth']=shard(r/'test-local-truth.jsonl','test-local-truth')
  counts['deployments']=shard(r/'deployments.jsonl','deployments')
 if o.stage=='complete':
  counts.update(json.loads((ROOT/'evidence/archived-record-counts-pre-timing.json').read_text()))
  counts['timing-events']=shard(r/'timing-events.jsonl','timing-events')
  counts['timing-deployments']=shard(r/'timing-deployments.jsonl','timing-deployments')
  if (r/'resource-samples.jsonl').exists():counts['resource-samples']=shard(r/'resource-samples.jsonl','resource-samples')
 for name in ['natural-environment.json','natural-resources.json','pre-timing-context.json','timing-end-context.json','timing-state.json','timing-resources.json','completion.json','payloads.json','execution-host.json']:
  if (r/name).exists():shutil.copy2(r/name,ROOT/'evidence'/name)
 logs={str(f.relative_to(r)):f.read_text() for f in r.rglob('*.log') if f.stat().st_size<1000000}
 with gzip.open(ROOT/'evidence/run-logs.json.gz','wt') as f:json.dump(logs,f)
 resource={'training_session_resources':json.loads((r/'train-v1/resources.json').read_text()),'phases':{p.stem:json.loads(p.read_text()) for p in (r/'train-v1').glob('*-resources.json')}}
 per_file={}
 for src in sorted((r/'train-v1').glob('*.jsonl')):
  statuses=collections.Counter();wall=0.;n=0
  for x in rows(src):
   n+=1;wall+=x.get('wall_seconds',0.);statuses[x.get('status','deployment')]+=1
  per_file[src.name]={'records':n,'statement_or_deployment_wall_seconds_sum':wall,'statuses':dict(statuses)}
 resource['per_file']=per_file
 resource['baseline_singleton_wall_seconds_sum']=sum(v['statement_or_deployment_wall_seconds_sum'] for k,v in per_file.items() if k=='baseline.jsonl' or k.startswith('oass_join_'))
 resource['truth_wall_seconds_sum']=per_file['truth.jsonl']['statement_or_deployment_wall_seconds_sum']
 resource['independent_truth_audit_wall_seconds_sum']=per_file['truth-audit.jsonl']['statement_or_deployment_wall_seconds_sum']
 payloads=json.loads((r/'payloads.json').read_text())
 resource['candidate_payloads']={table:{'candidates':sum(cid.startswith('public.'+table+':') for cid in payloads),'with_mcv_payload':sum(cid.startswith('public.'+table+':') and value is not None for cid,value in payloads.items())} for table in COLS}
 write_json(ROOT/'evidence/train-resource-note.json',resource)
 assert all(f.stat().st_size<10_000_000 for f in (ROOT/'evidence').iterdir() if f.is_file())
 write_json(ROOT/'evidence'/('archived-record-counts-'+o.stage+'.json'),counts);print(counts)
if __name__=='__main__':main()
