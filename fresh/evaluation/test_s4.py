"""Focused correctness tests; synthetic model tests never replace physical measurements."""
import gzip,itertools,json,math,sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import sha,write,digest
from freeze_matrix import load_primary
from risk import exact_order_stats,extension_count
from graphs import greedy_matching
from physical import predictions,physical_identity
from summarize import metrics,paired



def test_orientation_weights_full_permutation_extrema():
 ids=['a','b','c','d'];edges=[(0,1),(1,2),(2,3),(4,5)]
 class Scorer:
  def score(self,selected,mode,priority):
   matched=greedy_matching(priority,tuple(range(4)),edges)
   return float(sum((3,-2,7,1)[i] for i in matched)),{}
 d=SimpleNamespace(ids=ids,endpoints=dict(zip(ids,edges)));scorer=Scorer()
 r=exact_order_stats(d,scorer,tuple(range(4)),{})
 allvalues=[(scorer.score(None,'priority',o)[0],[ids[i] for i in o]) for o in itertools.permutations(range(4))]
 assert r['linear_extension_weight_sum']==24
 assert r['minimum_sum']==min(v for v,o in allvalues) and r['maximum_sum']==max(v for v,o in allvalues)
 assert r['uniform_mean_sum']==pytest.approx(sum(v for v,o in allvalues)/24)
 assert r['minimum_order_ids']==min(o for v,o in allvalues if v==r['minimum_sum'])
 assert extension_count(3,[(0,1),(1,2)])==1

def test_native_rounding_zero_and_baseline_operation_order():
 d=SimpleNamespace(ids=['a'],index={'a':0},endpoint_indices=[(0,1)],truth=np.ones(5),eligible=np.array([[False],[True],[True],[True],[True]]),base_sel=np.ones(5),simple=np.ones((5,1)),stat=np.array([[1],[0],[.5],[1.5],[2.5]]),rel_tuples=np.ones(5),baseline_raw=np.array([2.5,1,1,1,1]))
 v,accepted,count=predictions(d,['a']);assert list(v)==[2,1,1,2,2];assert list(count)==[0,1,1,1,1]

def test_physical_metrics_use_actual_not_replay_and_zero_truth():
 a=np.array([[2,1],[4,4]]) # deliberately mismatching actual and replay
 actual=metrics(a[:,0],np.array([0,2]));pred=metrics(a[:,1],np.array([0,2]))
 assert actual['MALE']!=pred['MALE'];assert actual['MALE']==pytest.approx(math.log(2))
 assert actual['Q95']==2
 assert physical_identity({'Node Type':'Seq Scan','Plan Rows':1,'Total Cost':2,'Filter':'x=1'})!=physical_identity({'Node Type':'Seq Scan','Plan Rows':1,'Total Cost':2,'Filter':'x=2'})

def test_pair_sign_denominators_and_two_aggregations():
 p=paired([1,9],[2,10]);assert p['A_win_tie_loss']==[2,0,0]
 assert p['relative_ratio_of_means']==pytest.approx(1/6)
 assert p['mean_slot_relative']==pytest.approx(.3)
 assert paired([0],[0])['relative_ratio_of_means'] is None
 assert paired([1],[1])['A_win_tie_loss']==[0,1,0]

def test_lossless_dictionary_preserves_all_calls_and_float_bits():
 from summarize import encode_batch
 d={};x=np.array([[[0.,-0.,1.,1.0000000000000002,7.,8.,9.,10.]]*2]*3)
 codes=encode_batch(x,d);other=x.copy();other[0,0,0]=-0.;codes2=encode_batch(other,d)
 vectors=np.frombuffer(b''.join(d),dtype=np.float64).reshape(-1,8)
 assert vectors[codes].tobytes()==x.tobytes()
 assert vectors[codes2].tobytes()==other.tobytes()
 assert codes.shape==(3,2) and len(d)==2

