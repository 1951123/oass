"""Current-run C-D net savings and omit-top sensitivity, after result freeze."""
import argparse,collections,math,statistics
from common import *

def compute(records):
 complete=[x for x in records if x['arms']['C']['complete'] and x['arms']['D']['complete']]
 ranked=sorted(complete,key=lambda x:(-x['weight']*(x['arms']['C']['median_ms']-x['arms']['D']['median_ms']),x['query_id']))
 savings=lambda x:x['weight']*(x['arms']['C']['median_ms']-x['arms']['D']['median_ms'])/1000
 net=math.fsum(map(savings,ranked));out={'complete_pairs':len(complete),'sample_size':len(records),'net_seconds':net,'net_positive':net>0,'scope':'full_sample' if len(complete)==len(records) else 'complete_subset_only','ranked_query_ids':[x['query_id'] for x in ranked]}
 for k in (1,10,100):
  saved=math.fsum(map(savings,ranked[:k]));out['top_'+str(k)]={'seconds':saved,'share_of_net_pct':100*saved/net if net!=0 else None}
 for k in (1,10):
  if len(complete)!=len(records):out['omit_'+str(k)]={'status':'incomplete_design_no_reweighting'};continue
  kept=collections.defaultdict(list)
  for x in ranked[k:]:kept[x['stratum']].append(x)
  strata={x['stratum'] for x in records}
  if set(kept)!=strata:out['omit_'+str(k)]={'status':'empty_retained_stratum'};continue
  c=d=0.
  for rr in kept.values():
   N=rr[0]['N_h'];c+=N*statistics.mean(x['arms']['C']['median_ms'] for x in rr)/1000;d+=N*statistics.mean(x['arms']['D']['median_ms'] for x in rr)/1000
  out['omit_'+str(k)]={'status':'descriptive_omit_top_sensitivity','net_seconds':c-d,'reduction_pct':100*(1-d/c) if c else None}
 out['interpretation']='Net-negative or zero shares are algebraic diagnostics, not a positive benefit concentration claim.'
 return out
if __name__=='__main__':
 records=[x for p in sorted((ROOT/'evidence').glob('timing-medians-*.jsonl.gz')) for x in rows(p)]
 write_json(ROOT/'evidence/concentration.json',compute(records))
