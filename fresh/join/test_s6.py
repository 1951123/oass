import hashlib
from common import clauses,rewrite,split_task,physical

def test_literal_padding_between_and_local_group_indices():
    sql='SELECT * FROM public.dmv11 WHERE "body_type" = \'4DSD \' AND "reg_valid_date" BETWEEN 1.0 AND 3.0 AND "suspension_indicator" = \'N\';'
    q={'sql':sql,'predicates':[{'column':'body_type','operator':'=','value':'4DSD '},{'column':'reg_valid_date','operator':'[]','value':[1.,3.]},{'column':'suspension_indicator','operator':'=','value':'N'}]}
    tasks={x['table']:x for x in split_task(q)}
    assert "'4DSD '" in tasks['registration']['sql']
    assert tasks['registration_status']['groups']=={'reg_valid_date':[0,1],'suspension_indicator':[2]}
    assert len(clauses(sql))==3
    assert 's."reg_valid_date" BETWEEN 1.0 AND 3.0' in rewrite(sql)
    assert tasks['registration']['task_id'].endswith(hashlib.sha256(tasks['registration']['sql'].encode()).hexdigest())

def test_physical_identity_excludes_estimates_retains_join_direction():
    a={'Node Type':'Hash Join','Plan Rows':1,'Hash Cond':'(r.geo_id = g.geo_id)','Plans':[{'Node Type':'Seq Scan','Relation Name':'registration'},{'Node Type':'Seq Scan','Relation Name':'geography'}]}
    b={**a,'Plan Rows':10}
    assert physical(a)==physical(b)
    assert physical(a)!=physical({**b,'Plans':list(reversed(b['Plans']))})

import math
import pytest
from run import stratified_sample
def test_sample_small_stratum_transfer_and_weights():
 ids=[str(i) for i in range(10000)];changed=set(ids[:5]);p={'sample_ranks':ids}
 sample=stratified_sample(changed,ids,p)
 assert len(sample)==512 and len({x['query_id'] for x in sample})==512
 assert sum(x['stratum']=='changed' for x in sample)==5
 assert math.isclose(math.fsum(x['weight'] for x in sample),10000)
 assert sample==stratified_sample(changed,ids[::-1],p)

def test_sample_regular_strata():
 ids=[str(i) for i in range(10000)];s=stratified_sample(set(ids[:2000]),ids,{'sample_ranks':ids})
 assert sum(x['stratum']=='changed' for x in s)==128
 assert sum(x['stratum']=='unchanged' for x in s)==384

from analyze import interval,weighted,certified_times,loss

def test_paired_fpc_direction_and_mean_units():
 s=[{'query_id':str(i),'stratum':h,'N_h':N,'n_h':2} for i,h,N in [(0,'a',4000),(1,'a',4000),(2,'b',6000),(3,'b',6000)]]
 r=interval({'0':1.,'1':3.,'2':-2.,'3':-4.},s)
 assert r['estimate']==pytest.approx(-1.)
 expected=.4**2*(1-2/4000)*2/2+.6**2*(1-2/6000)*2/2
 assert r['se']**2==pytest.approx(expected)
 assert r['ci95'][0]<-1<r['ci95'][1]
 assert interval({'0':1},s)['ci95'] is None

def test_complete_singleton_stratum_zero_sampling_variance():
 s=[{'query_id':'a','stratum':'a','N_h':1,'n_h':1},{'query_id':'b','stratum':'b','N_h':9999,'n_h':1}]
 assert interval({'a':2,'b':2},s)['status']=='insufficient_stratum_sample'
 s=[{'query_id':str(i),'stratum':'all','N_h':2,'n_h':2} for i in range(2)]
 assert interval({'0':1,'1':3},s)['se']==0

def test_timeout_is_missing_not_sixty_seconds():
 warm={'status':'ok','truth_equal':True}
 good={'status':'ok','same_as_frozen':True,'execution_ms':2.}
 assert certified_times(warm,[good,good,{'status':'timeout'}]) is None
 assert certified_times(warm,[good,good,good])==[2.,2.,2.]
 assert certified_times({'status':'truth_mismatch'},[good]*3) is None

def test_zero_floor_and_weighted_quantile():
 assert loss(1,0)==0 and loss(100,0)==pytest.approx(math.log(100))
 s=weighted([1,10,100],[.96,.03,.01])
 assert s['p95']==1 and s['p99']==10



def test_negative_net_savings_is_reported_not_forced_positive():
    from concentration import compute
    records=[]
    for i in range(12):
        records.append({'query_id':str(i),'stratum':'all','N_h':10000,'n_h':12,'weight':10000/12,
                        'arms':{'C':{'complete':True,'median_ms':1.},'D':{'complete':True,'median_ms':2.}}})
    out=compute(records)
    assert out['net_seconds']<0 and not out['net_positive']
    assert out['omit_10']['reduction_pct']==-100
    records[0]['arms']['D']['complete']=False
    assert compute(records)['omit_1']['status']=='incomplete_design_no_reweighting'


def test_monitor_relocated_sources_different_user_and_instance(tmp_path):
    from monitor import task_pids
    runtime=tmp_path/'new-run';source=tmp_path/'renamed-source'
    records={1:{'argv':['/bin/postgres','-D',str(runtime/'pgdata')],'ppid':0},
             2:{'argv':['postgres: another_user another_db idle'],'ppid':1},
             3:{'argv':['/bin/postgres','-D',str(tmp_path/'other/pgdata')],'ppid':0},
             4:{'argv':['postgres: another_user another_db idle'],'ppid':3},
             5:{'argv':['/bin/python',str(source/'run.py'),'timing','--runtime',str(runtime)],'ppid':0},
             6:{'argv':['/bin/python',str(source/'run.py'),'--runtime',str(runtime)+'-other'],'ppid':0},
             7:{'argv':['/bin/python',str(tmp_path/'other/run.py'),'--runtime',str(runtime)],'ppid':0},
             8:{'argv':['child'],'ppid':5}}
    assert task_pids(records,runtime,source,1)=={1,2,5,8}
    assert task_pids(records,runtime,source,3)=={5,8} # wrong postmaster is not adopted


