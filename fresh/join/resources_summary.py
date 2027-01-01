"""Summarize this run's existing resource samples; no database calls."""
import argparse,collections,os
from common import *

def main():
 p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);a=p.parse_args();r=a.runtime/'runs'
 samples=list(rows(r/'resource-samples.jsonl'));by={};peak_sum=0
 for x in samples:
  peak_sum=max(peak_sum,sum(z['rss_kib'] for z in x['processes']))
  for z in x['processes']:
   key=str(z['pid']);old=by.setdefault(key,{'command':z['cmd'].strip(),'last_cpu_seconds':0,'peak_sampled_rss_kib':0})
   old['last_cpu_seconds']=max(old['last_cpu_seconds'],z['cpu_ticks']/x['clock_ticks'])
   old['peak_sampled_rss_kib']=max(old['peak_sampled_rss_kib'],z['rss_kib'])
 truth=collections.Counter();truth_wall=0
 for x in rows(r/'test-local-truth.jsonl'):truth[x['source']]+=1;truth_wall+=x['wall_seconds']
 sizes={}
 for name,path in [('runtime',a.runtime),('runtime_observations',r),('git_evidence',ROOT/'evidence')]:
  files=[f for f in path.rglob('*') if f.is_file()];sizes[name]={'bytes':sum(f.stat().st_size for f in files),'allocated_bytes':sum(f.stat().st_blocks*512 for f in files),'files':len(files)}
 value={'resource_sample_count':len(samples),'sample_period_seconds':10,'first_sample_unix':samples[0]['time_unix'],'last_sample_unix':samples[-1]['time_unix'],'minimum_free_bytes':min(x['disk_available_bytes'] for x in samples),'sampled_processes':by,'last_observed_cpu_seconds_sum':sum(x['last_cpu_seconds'] for x in by.values()),'peak_sampled_process_RSS_sum_kib':peak_sum,'limitations':'10-second samples can miss short-lived processes. Last observed CPU is a lower-coverage accounting, not a complete host total. Summed RSS double-counts shared mappings; this is not unique physical RAM. Collection began after reconstruction, before Train acquisition.','test_local_truth_sources':dict(truth),'new_test_local_count_wall_seconds':truth_wall,'storage':sizes}
 write_json(ROOT/'evidence/resources-summary.json',value);print(json.dumps(value,ensure_ascii=False))
if __name__=='__main__':main()
