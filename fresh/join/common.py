"""S6 standalone Join adapter, ported from the source study/the source study; no historical input."""
import gzip,hashlib,importlib.util,json,os,re,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
REPO=ROOT.parents[1]
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
def digest(value):
 return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()

def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  while b:=f.read(8*1024*1024): h.update(b)
 return h.hexdigest()

def write_json(path,obj):
 Path(path).parent.mkdir(parents=True,exist_ok=True)
 Path(path).write_text(json.dumps(obj,sort_keys=True,indent=2,default=str)+'\n')

# Costs/estimates never enter identities. Query SQL is held fixed. Keep scan
# conditions, join algorithms/types, index choices and physical child order.
METRICS={'Startup Cost','Total Cost','Plan Rows','Plan Width','Actual Startup Time',
 'Actual Total Time','Actual Rows','Actual Loops','Output','Planning Time','Execution Time',
 'Inner Unique','Async Capable','Parallel Aware'}
def physical(node):
 out={k:v for k,v in node.items() if k not in METRICS and k!='Plans' and not k.startswith(('Actual ','Rows Removed','Shared ','Local ','Temp ','I/O '))}
 children=[physical(p) for p in node.get('Plans',[])]
 if node['Node Type']=='BitmapAnd': children.sort(key=digest)
 if children: out['Plans']=children
 return out

def children(node):
 return [p for p in node.get('Plans',[]) if p.get('Parent Relationship') not in ('InitPlan','SubPlan')]

def isjoin(n): return n.get('Node Type') in ('Hash Join','Merge Join','Nested Loop')

def leaves(n):
 if 'Relation Name' in n: return ((n.get('Schema','public'),n['Relation Name'],n.get('Alias')),)
 if n.get('Node Type')=='CTE Scan': return (('cte',n['CTE Name'],n.get('Alias')),)
 return tuple(sorted(x for c in children(n) for x in leaves(c)))

def logical(n):
 cs=[logical(c) for c in children(n)]
 side=[(p.get('Subplan Name'),logical(p)) for p in n.get('Plans',[]) if p.get('Parent Relationship') in ('InitPlan','SubPlan')]
 if isjoin(n):
  if n.get('Join Type')=='Inner': cs.sort(key=digest)
  base=['join',n.get('Join Type'),cs]
 elif 'Relation Name' in n or n.get('Node Type')=='CTE Scan': base=['leaf',leaves(n)]
 elif n['Node Type']=='Subquery Scan': base=['block',n.get('Alias'),cs]
 elif n['Node Type'] in ('Append','Merge Append'): base=['branches',cs]
 elif len(cs)==1: base=cs[0]
 else: base=[n['Node Type'],cs]
 return [base,side] if side else base

def join_nodes(plan):
 """Match block + alias multiset + join semantics, rejecting ambiguous keys."""
 result={}
 def visit(n,block=()):
  if n.get('Subplan Name'): block+=('subplan:'+n['Subplan Name'],)
  if n['Node Type']=='Subquery Scan': block+=('subquery:'+n.get('Alias',''),)
  if isjoin(n):
   key=json.dumps([block,leaves(n),n.get('Join Type')],sort_keys=True)
   result.setdefault(key,[]).append(n)
  for c in n.get('Plans',[]): visit(c,block)
 visit(plan)
 return result

def compare_plans(a,b):
 ja,jb=join_nodes(a),join_nodes(b)
 matched=[(ja[k][0],jb[k][0]) for k in ja.keys()&jb.keys() if len(ja[k])==len(jb[k])==1]
 return {'physical_changed':physical(a)!=physical(b),'logical_join_changed':logical(a)!=logical(b),
 'join_nodes_a':sum(map(len,ja.values())),'join_nodes_b':sum(map(len,jb.values())),
 'matched_join_nodes':len(matched),
 'unmatched_join_nodes_a':sum(map(len,ja.values()))-len(matched),
 'unmatched_join_nodes_b':sum(map(len,jb.values()))-len(matched),
 'join_estimate_changed':any(x['Plan Rows']!=y['Plan Rows'] for x,y in matched),
 'join_algorithm_changed':any(x['Node Type']!=y['Node Type'] for x,y in matched),
 'join_child_side_swapped':sum(leaves(children(x)[0])==leaves(children(y)[1]) and leaves(children(x)[1])==leaves(children(y)[0]) for x,y in matched),
 'join_comparison_complete':len(matched)==sum(map(len,ja.values()))==sum(map(len,jb.values())),
 **{label+'_matched_nodes':sum(x['Node Type']==y['Node Type']==kind for x,y in matched)
    for label,kind in [('hash','Hash Join'),('merge','Merge Join'),('nested_loop','Nested Loop')]},
 **{label+'_side_swaps':sum(x['Node Type']==y['Node Type']==kind and leaves(children(x)[0])==leaves(children(y)[1]) and leaves(children(x)[1])==leaves(children(y)[0]) for x,y in matched)
    for label,kind in [('hash','Hash Join'),('merge','Merge Join'),('nested_loop','Nested Loop')]}}

COLS={'registration':['record_type','registration_class','body_type','fuel_type','color'],
 'geography':['state','county'],'registration_status':['reg_valid_date','scofflaw_indicator','suspension_indicator','revocation_indicator']}
ALIASES={'registration':'r','geography':'g','registration_status':'s'}
OWNER={c:t for t,cols in COLS.items() for c in cols}
FROM='public.registration r JOIN public.geography g ON r.geo_id=g.geo_id JOIN public.registration_status s ON r.status_id=s.status_id'

def clauses(sql):
 """Extract whole original column expressions, including BETWEEN's AND.

Token spans preserve quoted literals (including escaped quotes and padding).
Only the already registered, single-relation conjunctive AreCEL shape is accepted.
"""
 where=sql.split(' WHERE ',1)[1].rstrip(';')
 pat=re.compile(r'"([a-z_]+)"\s+(?:BETWEEN\s+[^ ]+\s+AND\s+[^ ]+|(?:>=|<=|<>|=|<|>)\s+(?:\'(?:[^\']|\'\')*\'|[^ ]+)|IS(?: NOT)? NULL)',re.I)
 found=list(pat.finditer(where))
 assert found and ' AND '.join(m.group() for m in found)==where,where
 assert all(m[1] in OWNER for m in found)
 return [(m[1],m.group()) for m in found]

def rewrite(sql):
 parts=clauses(sql)
 predicates=[re.sub(r'^"([a-z_]+)"',lambda m:ALIASES[OWNER[m[1]]]+'.'+m[0],expr) for col,expr in parts]
 return 'SELECT COUNT(*) FROM '+FROM+' WHERE '+' AND '.join(predicates)+';'

def ordinary(c):
 return [x[0] for x in c.execute("SELECT row_to_json(s) FROM pg_statistic s JOIN pg_class c ON c.oid=s.starelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' ORDER BY s.starelid,s.staattnum,s.stainherit")]
def settings(c):return [x[0] for x in c.execute('SELECT row_to_json(s) FROM (SELECT name,setting,unit,source FROM pg_settings ORDER BY name)s')]
def relations(c):return [x[0] for x in c.execute("SELECT row_to_json(s) FROM (SELECT c.oid,c.relname,c.relkind,c.reltuples,c.relpages,c.relallvisible,pg_relation_size(c.oid) physical_bytes FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind IN ('r','i') ORDER BY c.oid)s")]


def rows(path):
 op=gzip.open if str(path).endswith('.gz') else open
 with op(path,'rt') as f:
  for line in f:yield json.loads(line)
def emit(f,x):f.write(json.dumps(x,separators=(',',':'),allow_nan=False)+'\n');f.flush()
def protocol():return json.loads((ROOT/'protocol.json').read_text())
def configure(c):
 for k,v in protocol()['gucs'].items():c.execute('SELECT set_config(%s,%s,false)',(k,v))
def workload():return list(rows(ROOT/'evidence/workload.jsonl.gz'))
write=write_json
def same_plan(a,b):return all(b.get(k)==v for k,v in a.items() if k!='Plans') and len(a.get('Plans',[]))==len(b.get('Plans',[])) and all(same_plan(x,y) for x,y in zip(a.get('Plans',[]),b.get('Plans',[])))
def finaljoin(n):
 if isjoin(n):return n
 for child in n.get('Plans',[]):
  found=finaljoin(child)
  if found:return found

def split_task(q):
 parts=clauses(q['sql']);out=[]
 for table in COLS:
  selected=[(col,sql) for col,sql in parts if OWNER[col]==table]
  if not selected:continue
  predicates=[{**p,'column':p['column'].lower()} for p in q['predicates'] if OWNER[p['column'].lower()]==table]
  condition=' AND '.join(sql for _,sql in selected)
  sql='SELECT * FROM public.'+table+' WHERE '+condition+';'
  groups={};index=0
  for col,_ in selected:
   predicate=next(x for x in predicates if x['column']==col);width=2 if predicate['operator']=='[]' else 1
   groups[col]=list(range(index,index+width));index+=width
  out.append({'groups':groups,'task_id':table+':'+hashlib.sha256(sql.encode()).hexdigest(),'table':table,'condition':condition,'sql':sql,'sql_sha256':hashlib.sha256(sql.encode()).hexdigest(),'predicates':predicates})
 return out

def analyze(c,r,table):
 c.execute("SELECT set_config('ess.analyze_sample_logical_context',%s,false),set_config('ess.analyze_sample_logical_import',%s,false)",('oass-join:'+table,str(r/'samples'/(table+'.bin'))))
 c.execute('ANALYZE public.'+table)
 c.execute('RESET ess.analyze_sample_logical_import; RESET ess.analyze_sample_logical_context')

def deploy(c,r,order,arm):
 from psycopg import sql
 start=time.monotonic();p=protocol();catalog={x['candidate_id']:x for x in p['candidates']}
 for name, in c.execute("SELECT stxname FROM pg_statistic_ext WHERE stxnamespace='public'::regnamespace"):
  assert name.startswith(('oass_join_',)),name
  c.execute(sql.SQL('DROP STATISTICS public.{}').format(sql.Identifier(name)))
 for cid in order:
  row=catalog[cid];name=row['statistic_name']
  c.execute(sql.SQL('CREATE STATISTICS public.{} (mcv) ON {} FROM public.{}').format(sql.Identifier(name),sql.SQL(',').join(map(sql.Identifier,row['columns'])),sql.Identifier(row['table'])))
  c.execute(sql.SQL('ALTER STATISTICS public.{} SET STATISTICS 100').format(sql.Identifier(name)))
 for table in COLS:analyze(c,r,table)
 objs=[x[0] for x in c.execute("SELECT row_to_json(s) FROM (SELECT e.oid,e.stxname,e.stxrelid,e.stxkeys::text,e.stxkind,e.stxstattarget,d.stxdmcv::text FROM pg_statistic_ext e JOIN pg_statistic_ext_data d ON d.stxoid=e.oid ORDER BY e.oid)s")]
 assert [x['stxname'] for x in objs]==[catalog[cid]['statistic_name'] for cid in order]
 for cid,x in zip(order,objs):
  payload=x.pop('stxdmcv');x['candidate_id']=cid;x['payload_sha256']=hashlib.sha256(payload.encode()).hexdigest() if payload else None
 base=json.loads((r/'runs/environment.json').read_text())
 assert digest(ordinary(c))==base['ordinary_statistics_sha256'],'ordinary statistics changed'
 assert relations(c)==base['relations'],'relation physical context changed'
 expected_path=r/'runs/payloads.json'
 expected=json.loads(expected_path.read_text()) if expected_path.exists() else {}
 for x in objs:
  cid=x['candidate_id']
  if cid in expected:assert expected[cid]==x['payload_sha256'],('MCV drift',cid)
  else:expected[cid]=x['payload_sha256']
 write_json(expected_path,expected)
 return {'arm':arm,'order':order,'objects':objs,'ordinary_statistics_sha256':base['ordinary_statistics_sha256'],'wall_seconds':time.monotonic()-start}
