"""PG16.14 native arithmetic and authoritative singleton eligibility checks."""
import math

def clamp(rows):
 if math.isnan(rows) or rows>1e100:return 1e100
 if rows<=1:return 1.0
 return float(round(rows))

def certify(document,relation_oid,oid=None,expected_clauses=0):
 diag=document['ESS Diagnostics'];assert diag['Status']=='complete'
 events=diag['Events'];assert diag['Event Count']==len(events)
 base=[x for x in events if x['type']=='base_estimate'];assert len(base)==1
 b=base[0];assert b['relation_oid']==relation_oid and b['rte_index']==1
 for k in ['rel_tuples','selectivity','nrows_preclamp','rows_postclamp']:assert math.isfinite(b[k]) and b[k]>=0
 assert b['rows_postclamp']==document['Plan']['Plan Rows']
 others=[x for x in events if x['type']!='base_estimate']
 if oid is None:assert not others;return b,None
 assert all(x['stat_oid']==oid and x['relation_oid']==relation_oid for x in others)
 selected=[x for x in others if x['type']=='mcv_selection'];estimate=[x for x in others if x['type']=='mcv_estimate'];claims=[x['clause_index'] for x in others if x['type']=='mcv_clause']
 assert len(selected)==len(estimate)==1 and selected[0]['key_count']==2
 assert len(claims)==len(set(claims))==expected_clauses==estimate[0]['clause_count']
 e=estimate[0]
 for k in ['simple_sel','stat_sel','mcv_sel','mcv_basesel','mcv_totalsel']:assert math.isfinite(e[k]) and 0<=e[k]<=1
 return b,e

def predict(base,estimates):
 # Preserved scalar order: remaining /= simple; product *= stat;
 # rows = rel_tuples * (product * remaining), then final clamp/rint.
 remaining=base['selectivity'];product=1.0
 for e in estimates:
  if remaining<0 or e['simple_sel']<=0:raise ValueError('invalid selectivity denominator')
  remaining/=e['simple_sel'];product*=e['stat_sel']
 raw=base['rel_tuples']*(product*remaining)
 return raw,clamp(raw)

def matching(order,eligible,columns):
 occupied=set();accepted=[]
 for cid in order:
  if cid in eligible and not occupied.intersection(columns[cid]):accepted.append(cid);occupied.update(columns[cid])
 return accepted
