import itertools,math,sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from data import Data
from graphs import iter_maximal_matchings,greedy_matching
from selection import Stage2Scorer,orientation_extrema,full_permutation_extrema,bounded_greedy
from baselines import cords_scores,statadvisor_style_select

def fixture():
 d=Data.__new__(Data);d.dataset='synthetic';d.ids=('a','b','c');d.index={c:i for i,c in enumerate(d.ids)}
 d.endpoints={'a':('x','y'),'b':('y','z'),'c':('z','w')};d.endpoint_indices=[(0,1),(1,2),(2,3)]
 d.truth=np.array([0,2,7,10]);d.base_sel=np.array([0.,.25,.7,1.]);d.rel_tuples=np.full(4,10.);d.baseline_raw=d.rel_tuples*d.base_sel
 d.eligible=np.array([[1,1,1],[1,1,1],[1,0,1],[0,0,0]],dtype=bool)
 d.simple=np.full((4,3),.5);d.stat=np.array([[0,.2,.3],[.1,.3,.5],[.2,.4,.3],[.1,.2,.3]])
 return d

def test_maximal_not_maximum_and_empty():
 assert set(iter_maximal_matchings(['a','b','c'],fixture().endpoints))=={('a','c'),('b',)}
 assert list(iter_maximal_matchings([],{}))==[()]

def test_full_permutation_values_and_witnesses():
 d=fixture();s=Stage2Scorer(d,iter_maximal_matchings)
 for k in range(4):
  for subset in itertools.combinations(range(3),k):
   a=orientation_extrema(d,subset,s.fixed(subset));b=full_permutation_extrema(d,s,[d.ids[i] for i in subset])
   for key in ('minimum_sum','maximum_sum','minimum_order_ids','maximum_order_ids'):assert a[key]==b[key]

def test_half_integer_and_raw_zero():
 d=fixture();d.baseline_raw=np.array([0.,.5,2.5,3.5]);d.truth=np.array([0,1,2,4])
 assert np.array_equal(d.loss_vector(np.arange(4),()),np.zeros(4))

def test_composition_scalar_matches_vector():
 d=fixture();matching=(2,0)
 expected=[]
 for i in range(4):
  p=1.;r=float(d.base_sel[i])
  for j in sorted(matching):r/=float(d.simple[i,j]);p*=float(d.stat[i,j])
  raw=float(d.rel_tuples[i])*(p*r)
  expected.append(abs(np.log(max(1.,np.rint(raw)))-np.log(max(1,int(d.truth[i])))))
 assert np.array_equal(d.loss_vector(np.arange(4),matching),expected)

def test_exact_tie_and_strict_stop():
 d=fixture();d.stat[:]=d.simple
 s=Stage2Scorer(d,iter_maximal_matchings);r=bounded_greedy(d,s,'priority')
 assert r['rounds'][0]['winner_id'] is None
 assert all(not r['budgets'][i]['indices'] for i in range(1,9))

def test_cords_complete_cells_and_degenerate():
 s=SimpleNamespace(columns=['x','y'],rows=[[0,0],[1,1]])
 assert cords_scores(s,{'a':('x','y')})['a'][0]==1
 s.rows=[[0,0],[0,1],[1,0],[1,1]]
 assert cords_scores(s,{'a':('x','y')})['a'][0]==0
 s.rows=[[None,None],[None,None]]
 assert cords_scores(s,{'a':('x','y')})['a'][0]==0

def test_statadvisor_ties_overlap_and_unit_budget():
 loss=lambda q,s: 3-len(s)
 r=statadvisor_style_select(candidate_ids=['b','a'],eligible_by_task={'q':['b','a']},weights={},task_loss=loss,budget=1)
 assert r.selected=={'a'}
 r=statadvisor_style_select(candidate_ids=['b','a'],eligible_by_task={'q':['b','a']},weights={},task_loss=loss,budget=2)
 assert r.selected=={'a','b'}


def test_standalone_without_repository_or_private_packages(tmp_path):
 import shutil,subprocess
 here=Path(__file__).resolve().parent
 for name in ('run.py','data.py','selection.py','graphs.py','baselines.py','common.py','protocol.json'):
  shutil.copy(here/name,tmp_path/name)
 (tmp_path/'probe.py').write_text("from run import source_identity\nfrom graphs import iter_maximal_matchings\nassert source_identity()['git_sha'] is None\nassert list(iter_maximal_matchings([],{})) == [()]\n")
 subprocess.run([sys.executable,str(tmp_path/'probe.py')],cwd=tmp_path,check=True)

def test_positive_candidate_exact_tie_uses_stable_id():
 d=fixture();d.endpoints={cid:('x','y') for cid in d.ids};d.endpoint_indices=[(0,1)]*3
 d.eligible[:]=True;d.simple[:]=1.;d.stat[:]=.5;d.truth[:]=1;d.base_sel[:]=1.;d.baseline_raw[:]=10.
 s=Stage2Scorer(d,iter_maximal_matchings);r=bounded_greedy(d,s,'priority')
 assert r['rounds'][0]['winner_id']=='a'
 assert r['rounds'][1]['winner_id'] is None
 assert all(r['budgets'][b]['indices']==[0] for b in range(1,9))



