"""Small task-owned resource sampler; process ancestry identifies PG workers."""
import argparse,json,os,time
from pathlib import Path

def task_pids(records,runtime,script_dir,postmaster):
 """Use exact argv paths and PG ancestry, never database/user display names."""
 runtime=runtime.resolve();script_dir=script_dir.resolve();roots=set()
 for pid,r in records.items():
  args=r['argv']
  def option(name,value):
   return any(a==name and i+1<len(args) and args[i+1]==str(value) for i,a in enumerate(args))
  if pid==postmaster and args and Path(args[0]).name=='postgres' and option('-D',runtime/'pgdata'):roots.add(pid)
  if args and Path(args[0]).name.startswith('python') and option('--runtime',runtime):
   if any(a.endswith('.py') and Path(a).resolve().parent==script_dir for a in args[1:]):roots.add(pid)
 selected=set(roots)
 while True:
  children={pid for pid,r in records.items() if r['ppid'] in selected}
  if children<=selected:return selected
  selected|=children

def sample(runtime,script_dir,proc=Path('/proc')):
 records={}
 for p in proc.iterdir():
  if not p.name.isdigit():continue
  try:
   args=[a.decode(errors='replace') for a in (p/'cmdline').read_bytes().split(b'\0') if a]
   s=(p/'stat').read_text().rsplit(')',1)[1].split();status=(p/'status').read_text()
   rss=next((line.split()[1] for line in status.splitlines() if line.startswith('VmRSS:')),'0')
   records[int(p.name)]={'argv':args,'ppid':int(s[1]),'cpu_ticks':int(s[11])+int(s[12]),'rss_kib':int(rss)}
  except (OSError,ValueError,IndexError):pass
 try:postmaster=int((runtime/'pgdata/postmaster.pid').read_text().splitlines()[0])
 except (OSError,ValueError,IndexError):postmaster=None
 return [{'pid':pid,'cmd':' '.join(records[pid]['argv']),**{k:records[pid][k] for k in ('cpu_ticks','rss_kib')}} for pid in sorted(task_pids(records,runtime,script_dir,postmaster))]

def main(runtime):
 runtime=runtime.resolve()
 with (runtime/'runs/resource-samples.jsonl').open('a') as f:
  while not (runtime/'runs/monitor-stop').exists():
   procs=sample(runtime,Path(__file__).resolve().parent);disk=os.statvfs(runtime)
   f.write(json.dumps({'time_unix':time.time(),'clock_ticks':os.sysconf('SC_CLK_TCK'),'processes':procs,'disk_available_bytes':disk.f_bavail*disk.f_frsize})+'\n');f.flush();time.sleep(10)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);main(p.parse_args().runtime)
