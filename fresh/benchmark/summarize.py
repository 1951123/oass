"""Recompute S5 timings and paired ratios from raw new-run records only."""
import argparse,collections,csv,gzip,json,math,statistics,tempfile
from pathlib import Path
from common import write
from run import DATASETS,METHODS,ALGORITHMS
from run_c import TRACKS

def read(p):
 with (gzip.open(p,'rt') if p.suffix=='.gz' else p.open()) as f:return json.load(f)
def lines(p):
 if not p.exists():return []
 with (gzip.open(p,'rt') if p.suffix=='.gz' else p.open()) as f:return [json.loads(x) for x in f if x.strip()]
def med(v):return statistics.median(v) if v else None
def ratio(x,y):
 if set(x)!=set(y) or set(x)!={1,2,3}:return None
 return med([x[k]/y[k] for k in (1,2,3)]) if all(y[k]>0 for k in y) else None
def csvwrite(p,rows):
 if not rows:return
 keys=list(dict.fromkeys(k for r in rows for k in r))
 with p.open('w') as f:
  w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)
def copygz(src,dst):
 with src.open('rb') as f,gzip.GzipFile(filename=str(dst),mode='wb',mtime=0) as g:g.write(f.read())

def unpack_archive(archive,runtime):
 """Recover the original runner records for offline summary regeneration."""
 for folder in ('ab/a','ab/b','c'):(runtime/folder).mkdir(parents=True,exist_ok=True)
 s=read(archive/'summary.json');ev=archive/'evidence'
 for label,folder in [('stage-a-records','a'),('stage-b-records','b')]:
  for r in read(ev/(label+'.json.gz')):
   name=f"{r['dataset']}-{r['method']}-{r['repeat']}" if folder=='a' else f"{r['dataset']}-{r['direction']}-{r['method']}-{r['repeat']}"
   write(runtime/'ab'/folder/(name+'.json'),r)
 fixed=read(ev/'fixed-diagnostic.json.gz')
 for n in DATASETS:
  write(runtime/'ab/b'/f'{n}-fixed-diagnostic.json',[{k:v for k,v in x.items() if k!='dataset'} for x in fixed if x['dataset']==n])
 for group in read(ev/'load-probes.json.gz'):
  for i,r in enumerate(group['repeats'],1):write(runtime/'ab'/f"load-{group['dataset']}-{i}.json",r)
 for target,key in [('ab/environment.json','environment_ab'),('ab/complete.json','AB_execution'),('c/environment.json','environment_c'),('c/complete.json','C_execution'),('c/selection-complete.json','C_selection_execution')]:write(runtime/target,s[key])
 for name in ('rounds.jsonl','cross.jsonl'):(runtime/'c'/name).write_bytes(gzip.decompress((ev/('stage-c-'+name+'.gz')).read_bytes()))

def summarize(runtime,out,s2summary):
 out.mkdir(parents=True,exist_ok=True);ev=out/'evidence';ev.mkdir(exist_ok=True)
 a=[];b=[];load=[];raw_a=[];raw_b=[];fixed=[]
 for n in DATASETS:
  probes=[read(runtime/'ab'/f'load-{n}-{r}.json') for r in (1,2,3)]
  load.append({'dataset':n,'median_seconds':med([p['wall_seconds'] for p in probes]),'maximum_peak_rss_kib':max(p['peak_rss_kib'] for p in probes),'repeats':probes})
  for m in METHODS:
   rs=[read(runtime/'ab/a'/f'{n}-{m}-{r}.json') for r in (1,2,3)];raw_a+=rs
   assert all(x['verification']['status']=='PASS' for x in rs)
   a.append({'dataset':n,'method':m,'repeats':3,'median_delivery_seconds':med([x['delivery_seconds'] for x in rs]),'median_selection_seconds':med([x['selection_seconds'] for x in rs]),'median_reorder_seconds':med([x['delivery_extra']['seconds'] if x['delivery_extra'] else 0 for x in rs]),'actual_k':len(rs[0]['result']['budgets']['8']['ids']),'stop_reason':rs[0]['result']['final_stop_reason'],'rounds':len(rs[0]['result']['rounds']),'max_process_peak_rss_kib':max(x['process_peak_rss_kib'] for x in rs)})
  for dr in ('global_min','global_max'):
   times={}
   for alg in ALGORITHMS:
    rs=[read(p) for r in (1,2,3) if (p:=runtime/'ab/b'/f'{n}-{dr}-{alg}-{r}.json').exists()];raw_b+=rs
    assert all(x['verification']['status']=='PASS' for x in rs)
    times[alg]={x['repeat']:x['selection_seconds'] for x in rs}
   b.append({'dataset':n,'objective':dr,'complete_repeats':len(set.intersection(*(set(v) for v in times.values()))),**{k+'_median_seconds':med(list(v.values())) for k,v in times.items()},'perm_over_dfs':ratio(times['full_permutation'],times['orientation_dfs']),'dfs_over_bound':ratio(times['orientation_dfs'],times['group_bound']),'perm_over_bound':ratio(times['full_permutation'],times['group_bound'])})
  fixed+=[{'dataset':n,**r} for r in read(runtime/'ab/b'/f'{n}-fixed-diagnostic.json')]
 work=[]
 for r in raw_b:
  for rd in r['rounds']:
   cs=rd['candidate_scores']
   work.append({'dataset':r['dataset'],'objective':r['direction'],'algorithm':r['method'],'repeat':r['repeat'],'depth':rd['depth'],'candidate_count':len(cs),'winner_id':rd['winner_id'],'failed_final_round':rd['winner_id'] is None,'table_seconds':math.fsum(x['table_build_seconds'] for x in cs),'inner_search_seconds':math.fsum(x['search_seconds'] for x in cs),'full_permutations':sum(math.factorial(len(x['selected_ids'])) for x in cs) if r['method']=='full_permutation' else None,**{k:sum(x[k] or 0 for x in cs) for k in ('leaves_scored','nodes_visited','nodes_pruned','bound_evaluations')}})
 csvwrite(out/'ablation-work.csv',work)
 for name,value in [('stage-a-records',raw_a),('stage-b-records',raw_b),('load-probes',load),('fixed-diagnostic',fixed)]:
  with gzip.GzipFile(filename=str(ev/(name+'.json.gz')),mode='wb',mtime=0) as f:f.write(json.dumps(value,separators=(',',':'),allow_nan=False).encode())
 rounds=lines(runtime/'c/rounds.jsonl');cross=lines(runtime/'c/cross.jsonl');cstats=[];depths=[]
 for n in DATASETS:
  for track in TRACKS:
   tracks=[]
   for rep in (1,2,3):
    rs=sorted([r for r in rounds if (r['dataset'],r['track'],r['repeat'])==(n,track,rep)],key=lambda r:r['depth']);cum=0
    for r in rs:
     cum+=r['actual_round_seconds'];depths.append({'dataset':n,'track':track,'repeat':rep,'depth':r['depth'],'status':r['status'],'round_seconds':r['actual_round_seconds'],'cumulative_seconds_including_timeout':cum,'candidates_completed':r['candidate_count_completed'],'candidates_expected':r['candidate_count_expected'],'stop_reason':r['stop_reason']})
    tracks.append({'repeat':rep,'completed_depth':max([r['depth'] for r in rs if r['status']=='complete'],default=0),'timeouts':sum(r['status']=='timeout' for r in rs),'elapsed_including_timeout':cum,'status':rs[-1]['status'] if rs else 'not_reached'})
   cstats.append({'dataset':n,'track':track,'B12_complete':sum(x['completed_depth']==12 for x in tracks),'common_completed_depth':min(x['completed_depth'] for x in tracks),'repetitions':tracks})
 cpaired=[]
 for n in DATASETS:
  for objective in ('global_min','global_max'):
   for depth in range(1,13):
    row={'dataset':n,'objective':objective,'depth':depth}
    for metric in ('round_seconds','cumulative_seconds_including_timeout'):
     v={}
     for alg in ('unpruned','group_bound'):
      rr=[x for x in depths if x['dataset']==n and x['track']==objective+'_'+alg and x['depth']==depth and x['status']=='complete']
      v[alg]={x['repeat']:x[metric] for x in rr}
      row[alg+'_'+metric+'_complete_repeats']=len(rr)
      row[alg+'_'+metric+'_median']=med(list(v[alg].values()))
     row[metric+'_paired_speedup']=ratio(v['unpruned'],v['group_bound'])
    cpaired.append(row)
 csvwrite(out/'forced-paired-speedups.csv',cpaired)
 cwork=[]
 for r in rounds:
  ds=[x['diagnostics'] for x in r['candidate_scores']]
  cwork.append({'dataset':r['dataset'],'track':r['track'],'repeat':r['repeat'],'depth':r['depth'],'status':r['status'],'completed_candidates':len(ds),'expected_candidates':r['candidate_count_expected'],
   **{k:sum(x.get(k,0) or 0 for x in ds) for k in ('conflict_pair_count','orientation_count','leaves_scored','nodes_visited','nodes_pruned','bound_evaluations')},
   'counter_scope':'completed candidates only; interrupted candidate work is not recorded'})
 csvwrite(out/'forced-search-work.csv',cwork)
 for filename in ('rounds.jsonl','cross.jsonl'):copygz(runtime/'c'/filename,ev/('stage-c-'+filename+'.gz'))
 src=read(s2summary)
 collection={n:src['datasets'][n]['acquisition'] for n in DATASETS}
 collection_cost={'explain_calls':sum(v['counts']['baseline_calls']+v['counts']['singleton_calls'] for v in collection.values()),'dataset_session_seconds_sum':math.fsum(v['session_seconds'] for v in collection.values()),'chunk_seconds_sum':math.fsum(v['acquisition_chunk_seconds'] for v in collection.values()),'parallel_wall_estimate_longest_session_seconds':max(v['session_seconds'] for v in collection.values()),'per_dataset':collection}
 summary={'A':a,'B':b,'C':cstats,'loading':load,'A_records':len(raw_a),'B_records':len(raw_b),'C_depth_paired_ratios':cpaired,'C_round_records':len(rounds),'C_cross_scores':{'attempted':len(cross),'complete':sum(r['status']=='complete' for r in cross),'timeouts':sum(r['status']=='timeout' for r in cross)},'environment_ab':read(runtime/'ab/environment.json'),'environment_c':read(runtime/'c/environment.json'),'C_execution':read(runtime/'c/complete.json'),'S2_collection':collection_cost,'timing_note':'Same-session serial rotated repetitions; paired ratio median, not ratio of medians. Search timers exclude independent checks and JSON serialization. Process RSS high-water marks may include loading/previous methods.'}
 # Conservative first-use estimate: sum of dataset session times + three-probe median load + four search medians.
 for m in METHODS:summary.setdefault('sum_four_dataset_delivery_medians',{})[m]=math.fsum(r['median_delivery_seconds'] for r in a if r['method']==m)
 summary['sum_four_dataset_load_medians']=math.fsum(r['median_seconds'] for r in load)
 summary['first_use_serial_addition_estimate_seconds']={m:collection_cost['dataset_session_seconds_sum']+summary['sum_four_dataset_load_medians']+s for m,s in summary['sum_four_dataset_delivery_medians'].items()}
 summary['AB_execution']=read(runtime/'ab/complete.json')
 summary['C_selection_execution']=read(runtime/'c/selection-complete.json')
 summary['resources']={'A_delivery_cpu_seconds_including_shared_prefix_per_delivery':math.fsum(r['cpu_seconds'] for r in raw_a),'B_search_cpu_seconds':math.fsum(r['cpu_seconds'] for r in raw_b),'C_round_cpu_seconds':math.fsum(r['cpu_seconds'] for r in rounds),'C_cross_cpu_seconds':math.fsum(r['cpu_seconds'] for r in cross),'AB_max_process_peak_rss_kib':max(r['process_peak_rss_kib'] for r in raw_a+raw_b),'C_cross_wall_seconds_sum':math.fsum(r['cross_score_seconds'] for r in cross),'note':'A delivery CPU includes the shared Joint prefix in both delivery definitions; it is not an actual process CPU total.'}
 write(out/'summary.json',summary);csvwrite(out/'table8-delivery.csv',a);csvwrite(out/'table9-ablation.csv',b);csvwrite(out/'forced-depths.csv',depths)
 tex=['% New S5 measurements. No historical timing values.','\\newcommand{\\rowsTime}{%']
 labels={'nominal':'Nominal','joint_greedy':'Joint-Greedy','reorder':'Reorder','local_min':'Local-Min','global_min':'Global-Min','global_max':'Global-Max','local_max':'Local-Max'}
 for m in METHODS:
  vals=[]
  for n in DATASETS:
   r=next(x for x in a if x['dataset']==n and x['method']==m);vals.append(f"{r['median_delivery_seconds']:.2f}"+(f" ({r['actual_k']})" if r['actual_k']<8 else ''))
  tex.append(labels[m]+' & '+' & '.join(vals)+' \\\\')
 tex+=['}','\\newcommand{\\rowsBound}{%']
 for r in b:
  cs=[next(x for x in cstats if x['dataset']==r['dataset'] and x['track']==r['objective']+'_'+s)['B12_complete'] for s in ('unpruned','group_bound')]
  tex.append(r['dataset']+' & '+labels[r['objective']]+' & '+' & '.join(f"{r[k]:.2f}" if r[k] is not None else '--' for k in ('perm_over_dfs','dfs_over_bound','perm_over_bound'))+f' & ({cs[0]},{cs[1]}) \\\\')
 tex+=['}'];(out/'tables8-9.tex').write_text('\n'.join(tex)+'\n');return summary
if __name__=='__main__':
 p=argparse.ArgumentParser()
 inputs=p.add_mutually_exclusive_group(required=True);inputs.add_argument('--runtime',type=Path);inputs.add_argument('--archive',type=Path)
 for k in ('out','s2summary'):p.add_argument('--'+k,type=Path,required=True)
 a=p.parse_args()
 if a.runtime:summarize(a.runtime,a.out,a.s2summary)
 else:
  with tempfile.TemporaryDirectory() as tmp:
   runtime=Path(tmp);unpack_archive(a.archive,runtime);summarize(runtime,a.out,a.s2summary)
