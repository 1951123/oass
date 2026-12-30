import json
import math
import statistics
import unittest
from oass import join, join_figure
from oass.study import read


class JoinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = join.derive()

    def test_complete_census_and_switches(self):
        r=self.result
        self.assertEqual((r['deployments'],r['timed']), (13,512))
        self.assertEqual(r['strata_population_sample'], {'changed':(801,128),'unchanged':(9199,384)})
        self.assertEqual(r['physical_switches'],dict(AD=148,BD=140,AB=17,CD=322,AC=446))
        self.assertEqual(r['changed_fact_estimates_CD'],3620)
        self.assertEqual(round(r['metrics']['D']['base'],4),.2356)
        self.assertEqual(round(r['metrics']['D']['join'],4),2.6381)
        self.assertEqual(round(r['metrics']['D']['seconds']),7211)

    def test_paired_finite_population_intervals(self):
        c=self.result['contrasts_seconds_or_risk_pp']
        for pair,pct,ci in [('AD',1.94,[-351,66]),('BD',1.96,[-355,67]),
                            ('AB',-.02,[-15,18]),('CD',4.46,[-558,-115])]:
            self.assertEqual(round(c[pair]['reduction_pct'],2),pct)
            self.assertEqual(list(map(round,c[pair]['ci95'])),ci)
        census=join.paired({'h':[1,3]}, {'h':(2,2)})
        self.assertEqual(census,dict(estimate=4,ci95=[4,4]))

    def test_concentration_and_reweighting(self):
        c=self.result['savings_concentration_CD']
        self.assertEqual(c['top_id'],'004516')
        for k,pct in [(1,28.30),(10,91.54),(100,111.59)]:
            self.assertEqual(round(c[f'top_{k}']['share_of_net_pct'],2),pct)
        self.assertEqual(round(c['omit_1']['reduction_pct'],2),3.27)
        self.assertEqual(round(c['omit_10']['reduction_pct'],2),.43)

    def test_risk_denominator_and_random_weights(self):
        m=self.result['metrics'];c=self.result['contrasts_seconds_or_risk_pp']['risk_pp']
        self.assertEqual({a for a,v in m.items() if 'risk_gt2' in v},{*join.RISK,'random_mean'})
        for k,v in m['random_mean'].items():
            self.assertAlmostEqual(v,statistics.mean(m[a][k] for a in join.RANDOM))
        self.assertAlmostEqual(c['estimate'],-.35982421875)
        self.assertEqual([round(x,2) for x in c['ci95']],[-.56,-.16])

    def test_case_median_nodes_and_payloads(self):
        c=join_figure.case();a,b=join_figure.labels(c['C'][2]),join_figure.labels(c['D'][2])
        self.assertEqual(round(c['C'][0],3),8.971)
        self.assertEqual(round(c['D'][0],3),.735)
        self.assertEqual(round(c['C'][0]/c['D'][0],2),12.21)
        self.assertEqual(c['C'][1],['body_type, color','fuel_type, record_type'])
        self.assertEqual(c['D'][1],['body_type, registration_class','fuel_type, record_type'])
        self.assertIn('3,524 loops',a[2][0]);self.assertIn('63 loops',b[2][0])
        self.assertEqual(a[3][1],'E 75  /  A 111,160')
        self.assertEqual(b[3][1],'E 1,527  /  A 111,160')

    def test_public_nodes_have_no_predicates(self):
        allowed={'Node Type','Parent Relationship','Relation Name','Index Name',
                 'Plan Rows','Actual Rows','Actual Loops','Plans'}
        def node(x):
            self.assertLessEqual(set(x),allowed)
            for c in x.get('Plans',[]):node(c)
        for a in read('join-case')['arms'].values():
            node(a['natural_plan'])
            for r in a['runs']:node(r['plan'])
        for name in ['join-case','join-design','join-census','join-timing','join-provenance']:
            text=json.dumps(read(name))
            for bad in ['/home/','/tmp/','SELECT ','WHERE ','password=','PGDATA']:
                self.assertNotIn(bad,text)
