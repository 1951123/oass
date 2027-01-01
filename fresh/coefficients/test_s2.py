import math,unittest
from replay import clamp,predict,matching,certify
from prepare_train import Query,Label,render

class ReplayTests(unittest.TestCase):
 def test_half_integer(self):
  self.assertEqual([clamp(x) for x in [0,0.5,1,1.5,2.5,3.5,4.5]],[1,1,1,2,2,4,4])
  self.assertEqual(clamp(math.nextafter(2.5,math.inf)),3);self.assertEqual(clamp(math.nextafter(2.5,0)),2)
 def test_zero_and_order(self):
  b={'selectivity':0.1,'rel_tuples':1000}
  self.assertEqual(predict(b,[{'simple_sel':0.2,'stat_sel':0}]),(0,1))
  self.assertEqual(predict(b,[{'simple_sel':0.2,'stat_sel':0.3},{'simple_sel':0.4,'stat_sel':0.5}]),(187.5,188))
  with self.assertRaises(ValueError):predict(b,[{'simple_sel':0,'stat_sel':0}])
 def test_competing_and_disjoint(self):
  cols={'ab':['a','b'],'bc':['b','c'],'de':['d','e']}
  self.assertEqual(matching(['ab','bc','de'],set(cols),cols),['ab','de'])
  self.assertEqual(matching(['bc','ab','de'],set(cols),cols),['bc','de'])
 def test_literal_preservation(self):
  spec={'source_columns':['A','B'],'columns':[['a','VARCHAR(64)'],['b','DOUBLE PRECISION']]}
  x=render(Query({'A':('=',"x' "),'B':('[]',(2,4))},2),'toy',spec,3,Label(0,0))
  self.assertIn("'x'' '",x['sql']);self.assertEqual(x['groups'],{'a':[0],'b':[1,2]});self.assertEqual(x['truth_rows'],0)
 def test_oid_mismatch_rejected(self):
  d={'Plan':{'Plan Rows':1},'ESS Diagnostics':{'Status':'complete','Event Count':1,'Events':[{'type':'base_estimate','relation_oid':2,'rte_index':1,'rel_tuples':10,'selectivity':0.1,'nrows_preclamp':1,'rows_postclamp':1}]}}
  with self.assertRaises(AssertionError):certify(d,1)
 def test_missing_and_incomplete_diagnostics_rejected(self):
  with self.assertRaises(KeyError):certify({'Plan':{'Plan Rows':1}},1)
  with self.assertRaises(AssertionError):certify({'ESS Diagnostics':{'Status':'truncated'}},1)
 def test_singleton_identity_and_group_coverage(self):
  import copy
  events=[{'type':'base_estimate','relation_oid':1,'rte_index':1,'rel_tuples':10,'selectivity':0.1,'nrows_preclamp':1,'rows_postclamp':1},
   {'type':'mcv_selection','relation_oid':1,'stat_oid':900,'key_count':2},
   {'type':'mcv_estimate','relation_oid':1,'stat_oid':900,'clause_count':3,'simple_sel':0.1,'stat_sel':0,'mcv_sel':0,'mcv_basesel':0.1,'mcv_totalsel':1}]
  events.extend({'type':'mcv_clause','relation_oid':1,'stat_oid':900,'clause_index':i} for i in range(3))
  d={'Plan':{'Plan Rows':1},'ESS Diagnostics':{'Status':'complete','Event Count':len(events),'Events':events}}
  self.assertEqual(certify(d,1,900,3)[1]['stat_sel'],0)
  with self.assertRaises(AssertionError):certify(d,1,899,3) # stale catalog OID
  with self.assertRaises(AssertionError):certify(d,1,900,2) # incomplete BETWEEN group
  bad=copy.deepcopy(d);bad['ESS Diagnostics']['Events'][-1]['clause_index']=0
  with self.assertRaises(AssertionError):certify(bad,1,900,3)
if __name__=='__main__':unittest.main()
