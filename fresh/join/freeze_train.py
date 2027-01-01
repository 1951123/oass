"""Freeze only original Train inputs, table-local occurrences and candidate pool."""
import argparse,itertools,collections
from common import *
p=argparse.ArgumentParser();p.add_argument('--train-input',type=Path,required=True);a=p.parse_args()
source=a.train_input;queries=list(rows(source));assert len(queries)==100000 and all(':train:' in q['query_id'] for q in queries)
unique={};counts=collections.Counter();pairs={t:set() for t in COLS};occs=[]
for q in queries:
 ts=split_task(q);occs.append({'query_id':q['query_id'],'original_sql_sha256':q['sql_sha256'],'tasks':[x['task_id'] for x in ts]})
 for task in ts:
  unique[task['task_id']]=task;counts[task['task_id']]+=1
  pairs[task['table']].update(itertools.combinations(sorted({p['column'] for p in task['predicates']}),2))
candidates=[]
for table in sorted(pairs):
 for pair in sorted(pairs[table]):
  candidates.append({'candidate_id':f'public.{table}:mcv100:'+','.join(pair),'schema':'public','table':table,'columns':list(pair),'kind':'mcv','statistics_target':100,'statistic_name':'oass_join_'+digest([table,pair])[:20]})
assert {t:len(v) for t,v in pairs.items()}=={'registration':10,'geography':1,'registration_status':6}
p={'stage':'S6','source_build':'S1 minimal PG16.14 patch; recorded in environment.json','research_base':os.popen('git rev-parse HEAD').read().strip(),
 'retrospective':True,'train_source':{'sha256':sha(source),'original':'AreCEL DMV11 official Train; current S2 source-decoded SQL'},
 'candidates':candidates,'budget':8,'objective':'Native Estimator Replay post-clamp MALE; unit nonempty table-task occurrence; no epsilon',
 'tie_break':'strict improvement; ascending stable candidate ID; exact-order ties lexicographic',
 'gucs':{'application_name':'oass','default_statistics_target':'100','enable_indexonlyscan':'off','enable_bitmapscan':'on',
 'ess.whatif_mcv_enabled':'off','ess.whatif_stats_enabled':'off','ess.whatif_stats_subset':'',
 'geqo':'on','geqo_seed':'0','geqo_threshold':'12','join_collapse_limit':'8','from_collapse_limit':'8',
 'max_parallel_workers':'0','max_parallel_workers_per_gather':'0','max_parallel_maintenance_workers':'0','work_mem':'16MB','statement_timeout':'60000'},
 'methods':['cords','statadvisor','nominal','joint_greedy','local_min','global_min','local_max','global_max'],
 'random_seed':67120261229,'sample_ranks':json.loads((ROOT/'sampling-ranks.json').read_text()),'schedule_seed':67113,
 'sample_rule':{'changed':'any physical-plan difference among all 13 arms','target_changed':128,'target_unchanged':384,'short_stratum':'take all; transfer deficit'},
 'timing':{'maximum_warmups':6656,'maximum_measurements':19968,'repeats':3,'statement_timeout_seconds':60,'wall_limit_seconds':43200,'batch_size':13},
 'analysis':{'primary':'D minus A paired workload seconds; relative change to A','risk_set':['C','D',*[f'R{i}' for i in range(1,9)]],
 'risk_thresholds':[2,5,10],'interval':'paired stratified SRSWOR normal 95%, finite-population correction; conditional on eight frozen draws',
 'weights':'N_h/n_h; common complete pairs, no nonresponse reweighting','quantile':'inverse weighted empirical CDF','random':'uniform shuffles with replacement; keep duplicates and 1/8 weights'}}
write_json(ROOT/'protocol.json',p)
outputs={'train-tasks.jsonl.gz':[{**v,'multiplicity':counts[k]} for k,v in sorted(unique.items())]}
outputs.update({f'train-occurrences-{i//25000:03}.jsonl.gz':occs[i:i+25000] for i in range(0,len(occs),25000)})
for name,items in outputs.items():
 with gzip.open(ROOT/'evidence'/name,'wt') as f:
  for x in items:emit(f,x)
 assert (ROOT/'evidence'/name).stat().st_size<10_000_000
write_json(ROOT/'evidence/train-input-summary.json',{'source_occurrences':100000,'task_occurrences':sum(counts.values()),'unique_tasks':len(unique),'per_table':{t:{'occurrences':sum(counts[k] for k,v in unique.items() if v['table']==t),'unique':sum(v['table']==t for v in unique.values()),'candidates':len(pairs[t])} for t in COLS},'occurrence_storage':{'records':len(occs),'uncompressed_jsonl_sha256':hashlib.sha256(b''.join(gzip.open(ROOT/'evidence'/name,'rb').read() for name in sorted(outputs) if name.startswith('train-occurrences-'))).hexdigest()},'sha256':{name:sha(ROOT/'evidence'/name) for name in outputs}})
print((ROOT/'evidence/train-input-summary.json').read_text())
