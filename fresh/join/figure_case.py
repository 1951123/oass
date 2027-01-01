"""Current-run Figure 5 only; never target a missing/non-sampled query for timing."""
import argparse,statistics
from common import *
from analyze import read

def derive(runtime):
 qid='001510';sample=protocol()['timing']['sample']
 if qid not in {x['query_id'] for x in sample}:return {'query_id':qid,'status':'NOT_IN_CURRENT_SAMPLE','extra_targeted_timing':False}
 events=list(read(runtime,'timing-events'));deps={digest(x):x for x in read(runtime,'deployments')};query=next(q for q in workload() if q['query_id']==qid);out={'query_id':qid,'status':'COMPLETE','sql':query['sql'],'truth':query['truth'],'arms':{}}
 for arm in ('C','D'):
  rr=[x for x in events if x['query_id']==qid and x['arm']==arm and x['phase']>0]
  warm=[x for x in events if x['query_id']==qid and x['arm']==arm and x['phase']==0]
  if len(rr)!=3 or not all(x['status']=='ok' and x['same_as_frozen'] for x in rr) or len(warm)!=1 or not warm[0].get('truth_equal'):
   return {'query_id':qid,'status':'INCOMPLETE_CURRENT_PAIR','extra_targeted_timing':False}
  median=sorted(rr,key=lambda x:(x['execution_ms'],x['phase']))[1]
  raw=next(x for x in read(runtime,'natural-'+arm) if x['query_id']==qid);dep=deps[raw['deployment_sha256']];oids={int(x['oid']):x['candidate_id'] for x in dep['objects']}
  used=[{'table_oid':x['relation_oid'],'stat_oid':x['stat_oid'],'candidate_id':oids[int(x['stat_oid'])]} for x in raw['response'][0]['ESS Diagnostics']['Events'] if x['type']=='mcv_selection']
  out['arms'][arm]={'median_execution_ms':median['execution_ms'],'median_phase':median['phase'],'used_mcv':used,'plan':median['response'][0]['Plan'],'natural_source':f'natural-{arm}.jsonl','timing_source':'timing-events.jsonl','payloads':{x['candidate_id']:x['payload_sha256'] for x in dep['objects']}}
 assert out['arms']['C']['payloads']==out['arms']['D']['payloads']
 return out

def draw(case):
 if case['status']!='COMPLETE':return
 import matplotlib
 matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 fig,axs=plt.subplots(1,2,figsize=(11,6.5))
 for ax,arm in zip(axs,('C','D')):
  root=case['arms'][arm]['plan'];nodes=[];edges=[];leaf=[0]
  def visit(n,depth=0,parent=None):
   i=len(nodes);nodes.append([n,0,depth]);children=n.get('Plans',[])
   if children:
    ix=[visit(c,depth+1,i) for c in children];nodes[i][1]=sum(nodes[j][1] for j in ix)/len(ix)
   else:nodes[i][1]=leaf[0];leaf[0]+=1
   if parent is not None:edges.append((parent,i))
   return i
  visit(root);width=max(leaf[0]-1,1);depth=max(n[2] for n in nodes)
  coords=[(.12+.76*x/width,.9-.78*d/max(depth,1)) for n,x,d in nodes]
  for i,j in edges:ax.annotate('',coords[j],coords[i],arrowprops={'arrowstyle':'->','color':'.45','lw':.8})
  for (n,_,d),(x,y) in zip(nodes,coords):
   label=n['Node Type']
   if n.get('Relation Name'):label+=': '+n['Relation Name'].replace('registration_status','status')
   if n.get('Index Name'):label+='\n'+n['Index Name'].replace('registration_status_pkey','status PK').replace('registration_','fact ')
   label+=f"\nE {n['Plan Rows']:,}; A {n.get('Actual Rows',0):,}; loops {n.get('Actual Loops',0):,}"
   ax.text(x,y,label,ha='center',va='center',fontsize=8.5,bbox={'boxstyle':'round,pad=.35','fc':'.96','ec':'.4'},transform=ax.transAxes)
  ax.set_title(f"{arm}: {'Canonical' if arm=='C' else 'Train-Min'}\nmedian {case['arms'][arm]['median_execution_ms']/1000:.3f} s",fontsize=11);ax.set_axis_off()
 fig.suptitle('DMV11 001510: simplified current measured plans',fontsize=12)
 used=['; '.join(x['candidate_id'].replace('public.','').replace(':mcv100:',': ') for x in case['arms'][a]['used_mcv']) for a in ('C','D')]
 fig.text(.5,.015,'E: Plan Rows; A: rounded Actual Rows per loop; loops: Actual Loops. Filters omitted.\nMCV at frozen natural planning: C: '+used[0]+'\nD: '+used[1],ha='center',fontsize=8)
 fig.tight_layout(rect=(0,.085,1,1));fig.savefig(ROOT/'figure5-current.pdf',bbox_inches='tight');plt.close(fig)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path);a=p.parse_args();case=derive(a.runtime);write_json(ROOT/'evidence/figure5-case.json',case);draw(case);print(case['status'])
