"""Depth-major B1–B12 bounded searches; six hours selection, two hours cross-score."""
import argparse,json,os,signal,time,resource
from pathlib import Path
from common import write
from graphs import iter_maximal_matchings
from selection import Stage2Scorer
from run import DATASETS,load,environment
from forced import forced_round,cross_score,RoundTimeout,_alarm,append_jsonl,read_jsonl
TRACKS=('local_min','local_max','global_min_unpruned','global_min_group_bound','global_max_unpruned','global_max_group_bound')

def cross_deadline(path, stage_started, now=None):
 now=time.time() if now is None else now
 if path.exists():
  state=json.loads(path.read_text())
  assert state['stage_started_unix']==stage_started
 else:
  # A prior cross stream without its original clock cannot gain a fresh cap.
  assert not (path.parent/'cross.jsonl').exists(), 'Missing original cross-stage clock'
  state={'stage_started_unix':stage_started,'cross_started_unix':now,
         'total_deadline_unix':stage_started+28800,
         'cross_deadline_unix':min(stage_started+28800,now+7200)}
  write(path,state)
 return state['cross_deadline_unix']

def main():
 p=argparse.ArgumentParser();p.add_argument('--s2',type=Path,required=True);p.add_argument('--primary',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--resume',action='store_true');a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
 meta=a.out/'environment.json'
 if meta.exists():
  assert a.resume;env=json.loads(meta.read_text());assert env['source_files']==environment()['source_files'];started=env['started_unix']
 else:
  assert not a.resume;started=time.time();write(meta,{**environment(),'started_unix':started,'search_cap_seconds':21600,'cross_cap_seconds':7200,'total_cap_seconds':28800,'round_cap_seconds':120})
 elapsed=time.time()-started;origin=time.monotonic()-elapsed;search_deadline=origin+21600;total_deadline=origin+28800
 data={};scorers={}
 for n in DATASETS:
  data[n],_=load(a.s2,n,a.primary);scorers[n]=Stage2Scorer(data[n],iter_maximal_matchings)
 rows=read_jsonl(a.out/'rounds.jsonl');done={(r['dataset'],r['track'],r['repeat'],r['depth']) for r in rows};stopped={(r['dataset'],r['track'],r['repeat']) for r in rows if r['status']!='complete'}
 for depth in range(1,13):
  for di,n in enumerate(DATASETS):
   for rep in range(1,4):
    rotation=(di+rep-1+depth-1)%len(TRACKS)
    for track in TRACKS[rotation:]+TRACKS[:rotation]:
     key=(n,track,rep)
     if (*key,depth) in done or key in stopped or time.monotonic()>=search_deadline:continue
     prev=next((r for r in reversed(rows) if (r['dataset'],r['track'],r['repeat'],r['depth'])==(*key,depth-1)),None)
     if depth>1 and (not prev or prev['status']!='complete'):continue
     ids=prev['selected_ids_after'] if prev else [];prefix=tuple(data[n].index[c] for c in ids)
     scorers[n].keep();cpu=time.process_time();r=forced_round(data[n],track,prefix,depth,search_deadline,scorers[n]);scorers[n].keep()
     r.update(repeat=rep,rotation=rotation,cpu_seconds=time.process_time()-cpu,process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
     if r['status']=='timeout' and time.monotonic()>=search_deadline:r['stop_reason']='selection_total_budget_exhausted'
     if r['status']=='complete':r['insertion_order_after']=(prev['insertion_order_after'] if prev else [])+[r['winner_id']]
     append_jsonl(a.out/'rounds.jsonl',r);rows.append(r);done.add((*key,depth))
     if r['status']!='complete':stopped.add(key)
     print(n,track,rep,depth,r['status'],round(r['actual_round_seconds'],2),r['candidate_count_completed'],flush=True)
  if time.monotonic()>=search_deadline:break
 write(a.out/'selection-complete.json',{'seconds_since_stage_start':time.time()-started,'rounds':len(rows),'budget_exhausted':time.monotonic()>=search_deadline})
 grouped={}
 for r in rows:
  if r['status']!='complete':continue
  win=next(x for x in r['candidate_scores'] if x['candidate_id']==r['winner_id'])
  grouped.setdefault((r['dataset'],tuple(r['selected_ids_after'])),[]).append({'track':r['track'],'repeat':r['repeat'],'depth':r['depth'],'winner_objective_sum':r['winner_objective_sum'],'winner_diagnostics':win['diagnostics'],'insertion_order':r['insertion_order_after']})
 cross_path=a.out/'cross.jsonl';crossdone={(r['dataset'],tuple(r['selected_ids'])) for r in read_jsonl(cross_path)};deadline=time.monotonic()+cross_deadline(a.out/'cross-clock.json',started)-time.time()
 for (n,ids),sources in sorted(grouped.items(),key=lambda x:(len(x[0][1]),x[0])):
  if (n,ids) in crossdone or time.monotonic()>=deadline:continue
  t=time.perf_counter();c=time.process_time();old=signal.signal(signal.SIGALRM,_alarm);signal.setitimer(signal.ITIMER_REAL,min(120,max(.001,deadline-time.monotonic())))
  try:r=cross_score(data[n],list(ids),sources,scorers[n]);r['status']='complete'
  except RoundTimeout:r={'dataset':n,'selected_ids':list(ids),'sources':sources,'status':'timeout','stop_reason':'cross_total_budget_exhausted' if time.monotonic()>=deadline else 'cross_score_120s_timeout','cross_score_seconds':time.perf_counter()-t}
  finally:signal.setitimer(signal.ITIMER_REAL,0);signal.signal(signal.SIGALRM,old);scorers[n].keep()
  r['cpu_seconds']=time.process_time()-c;append_jsonl(cross_path,r);print('cross',n,len(ids),r['status'],round(r['cross_score_seconds'],2),flush=True)
 write(a.out/'complete.json',{'status':'BOUNDED_RUN_FINISHED','stage_wall_seconds':time.time()-started,'rounds_attempted':len(rows),'cross_sets_expected':len(grouped),'cross_sets_attempted':len(read_jsonl(cross_path)),'cross_budget_exhausted':time.monotonic()>=deadline,'total_budget_seconds':28800,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
if __name__=='__main__':main()
