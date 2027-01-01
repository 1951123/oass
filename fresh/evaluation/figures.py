"""Vector figures and compact tables from frozen S4 results only."""
import argparse,json,csv
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
METHODS=['cords','statadvisor','joint_greedy','nominal','local_min','global_min','global_max','local_max']
NAMES=['CORDS','StatAdvisor','Joint-Greedy','Nominal','Local-Min','Global-Min','Global-Max','Local-Max']
DS=['census13','forest10','dmv11','power7']
TITLES={'census13':'Census13','forest10':'Forest10','dmv11':'DMV11','power7':'Power7'}
COLORS=['the source study','#b07b27','#56a0b0','the source studyac','#b58abb','#b52b34','the source studye','#6d8544']

def make(evidence,out):
 s=json.loads((evidence/'summary.json').read_text());out.mkdir(parents=True,exist_ok=True)
 plt.rcParams.update({'font.family':'serif','font.size':9,'axes.labelsize':9,'legend.fontsize':8,'pdf.fonttype':42,'ps.fonttype':42})
 rq={a['id']:a for a in s['rq1']};slot={slot:r for r in s['rq2'] for slot in r['logical_slots']}
 fig,axs=plt.subplots(1,4,figsize=(7.05,2.25))
 for ax,n in zip(axs,DS):
  for method,label,color in zip(METHODS,NAMES,COLORS):
   ax.plot(range(1,9),[rq[f'{n}|{method}|B{b}']['MALE'] for b in range(1,9)],label=label,color=color,marker='.',lw=1)
  ax.axhline(rq[n+'|noext']['MALE'],color='black',ls=':',lw=.8);ax.set_title(TITLES[n]);ax.set_xlabel('Object budget');ax.set_xticks([1,3,5,8]);ax.grid(alpha=.2)
 axs[0].set_ylabel('Test MALE');h,l=axs[0].get_legend_handles_labels();fig.legend(h,l,ncol=4,loc='lower center',bbox_to_anchor=(.5,-.03));fig.tight_layout(rect=[0,.17,1,1]);fig.savefig(out/'rq1-budget-curves.pdf',bbox_inches='tight');fig.savefig(out/'rq1-budget-curves.png',dpi=180,bbox_inches='tight');plt.close(fig)
 # All views use preselected samples, never force Test extrema into the population.
 fig,axs=plt.subplots(2,4,figsize=(7.05,4.5),sharex=True)
 for col,n in enumerate(DS):
  for row,b in enumerate((5,8)):
   ax=axs[row,col]
   for i,(method,color) in enumerate(zip(METHODS,COLORS)):
    r=slot[f'{n}|{method}|B{b}'];d=r['preselected_MALE'];ax.plot([i,i],[d['min'],d['max']],color=color,lw=2);ax.plot(i,d['median'],'o',color=color,ms=3)
   ax.set_title(f'{TITLES[n]}, B{b}');ax.grid(axis='y',alpha=.2)
 for ax in axs[-1]:ax.set_xticks(range(8),NAMES,rotation=65,ha='right')
 for ax in axs[:,0]:ax.set_ylabel('Sampled Test MALE')
 fig.tight_layout();fig.savefig(out/'rq2-preselected-ranges.pdf',bbox_inches='tight');fig.savefig(out/'rq2-preselected-ranges.png',dpi=180,bbox_inches='tight');plt.close(fig)
 fig,axs=plt.subplots(1,2,figsize=(7.05,2.5))
 for n,color in zip(DS,COLORS):
  ss=[x for x in s['rq2'] if x['dataset']==n];axs[0].scatter([r['test']['conflict_pair_count'] for r in ss],[r['preselected_rows_sensitive_queries']/100 for r in ss],label=TITLES[n],s=22,color=color)
  axs[1].scatter([r['test_lower_relaxation_gap']*100 for r in ss],[r['test_upper_relaxation_gap']*100 for r in ss],s=22,color=color)
 axs[0].set_xlabel('Shared-attribute conflict pairs');axs[0].set_ylabel('Queries with varying rows (%)');axs[0].legend(frameon=False,ncol=2)
 axs[1].set_xlabel('Lower relaxation gap (%)');axs[1].set_ylabel('Upper relaxation gap (%)')
 for ax in axs:ax.grid(alpha=.2)
 fig.tight_layout();fig.savefig(out/'rq2-structure-relaxation.pdf',bbox_inches='tight');plt.close(fig)
 # Paper Figure 3: exact intervals, uniform mean, actual Train deployment.
 fig,axs=plt.subplots(1,4,figsize=(7.05,2.8),sharey=True)
 for ax,n in zip(axs,DS):
  for i,(method,color) in enumerate(zip(METHODS,COLORS)):
   r=slot[f'{n}|{method}|B8']['test'];lo=r['minimum_sum']/10000;hi=r['maximum_sum']/10000
   ax.plot([lo,hi],[i,i],color=color,lw=2);ax.plot(r['uniform_mean_sum']/10000,i,'o',color=color,ms=4);ax.plot(rq[f'{n}|{method}|B8']['MALE'],i,'s',mfc='white',mec='black',ms=4)
  ax.set_title(TITLES[n]);ax.set_xlabel('Test MALE');ax.xaxis.set_major_locator(MaxNLocator(nbins=2));ax.grid(axis='x',alpha=.2)
 axs[0].set_yticks(range(8),NAMES);axs[0].invert_yaxis();fig.tight_layout();fig.savefig(out/'rq2-b8-order-spread.pdf',bbox_inches='tight');fig.savefig(out/'rq2-b8-order-spread.png',dpi=180,bbox_inches='tight');plt.close(fig)
 # Paper Figure 4: exact additive decomposition, not ratios of rounded numbers.
 fig,ax=plt.subplots(figsize=(3.45,2.8));labels=[];means=[];tails=[]
 for n in DS:
  for b in (5,8):
   a=slot[f'{n}|nominal|B{b}']['test'];z=slot[f'{n}|global_max|B{b}']['test'];mu=(a['uniform_mean_sum']-z['uniform_mean_sum'])/10000;total=(a['maximum_sum']-z['maximum_sum'])/10000
   labels.append(f'{TITLES[n]} B{b}');means.append(mu);tails.append(total-mu)
 y=np.arange(8);ax.barh(y,means,color='.2',label='Lower mean');ax.barh(y,tails,left=means,color='.65',label='Smaller gap to maximum');ax.set_yticks(y,labels);ax.invert_yaxis();ax.set_xlabel('Reduction in worst-case Test MALE');ax.legend(frameon=False,fontsize=7,loc='upper center',bbox_to_anchor=(.5,1.18),ncol=2);ax.grid(axis='x',alpha=.2);fig.tight_layout();fig.savefig(out/'risk-components.pdf',bbox_inches='tight');fig.savefig(out/'risk-components.png',dpi=180,bbox_inches='tight');plt.close(fig)
 # Tables are standalone tabular fragments; no manuscript is modified.
 lines=['% Source: S4 summary.json; new physical Test observations.','\\begin{tabular}{lrrrrrrrr}','\\toprule','Method & \\multicolumn{2}{c}{Census13} & \\multicolumn{2}{c}{Forest10} & \\multicolumn{2}{c}{DMV11} & \\multicolumn{2}{c}{Power7} \\\\',' & B5 & B8 & B5 & B8 & B5 & B8 & B5 & B8 \\\\','\\midrule']
 for method,label in zip(METHODS,NAMES):
  vals=[rq[f'{n}|{method}|B{b}']['MALE'] for n in DS for b in (5,8)];lines.append(label+' & '+' & '.join(f'{v:.4f}' for v in vals)+' \\\\')
 lines+=['\\bottomrule','\\end{tabular}'];(out/'rq1-b5-b8.tex').write_text('\n'.join(lines)+'\n')
 lines=['% A is Global-Max; positive reductions favor A. Eight equally weighted dataset/budget slots.','\\begin{tabular}{llrrrr}','\\toprule','B & Test order & Mean A & Mean B & Reduction & A W/T/L \\\\','\\midrule']
 for method,label in [('nominal','Nominal'),('local_max','Local-Max')]:
  for measure in ('canonical','uniform','shared_worst'):
   c=s['comparisons'][f'global_max_vs_{method}|{measure}'];lines.append(f"{label} & {measure.replace('_',' ')} & {c['mean_A']:.4f} & {c['mean_B']:.4f} & {100*c['relative_ratio_of_means']:.2f}\\% & "+'/'.join(map(str,c['A_win_tie_loss']))+' \\\\')
 lines+=['\\bottomrule','\\end{tabular}'];(out/'global-max-order-comparison.tex').write_text('\n'.join(lines)+'\n')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--evidence',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();make(a.evidence,a.out)
