"""After first Git freeze only: decode original DMV11 Test and preserve occurrence IDs."""
import argparse,io,tarfile
from common import *
S2=ROOT.parent/'coefficients'
decode=module('s6_decode_arecel',S2/'prepare_train.py')
p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);a=p.parse_args()
assert 'orders' in protocol(), 'Train selection must be frozen first'
assert not (ROOT/'evidence/workload.jsonl.gz').exists()
inputs=json.loads((S2/'inputs.json').read_text());assert sha(a.archive)==inputs['archive_sha256']
parts={}
with tarfile.open(a.archive,'r|gz') as tar:
 for entry in tar:
  name=entry.name.removeprefix('./')
  if name not in ('data/dmv11/workload/base.pkl','data/dmv11/workload/base-original-label.pkl'):continue
  raw=tar.extractfile(entry).read();assert hashlib.sha256(raw).hexdigest()==inputs['members'][name]
  obj=decode.ArchiveUnpickler(io.BytesIO(raw)).load();parts[name]=obj['test'];del obj
spec=json.loads((ROOT.parent/'prepare/datasets.json').read_text())['datasets']['dmv11']
qs=parts['data/dmv11/workload/base.pkl'];truth=parts['data/dmv11/workload/base-original-label.pkl'];assert len(qs)==len(truth)==10000
with gzip.open(ROOT/'evidence/workload.jsonl.gz','wt') as f:
 for i,(q,t) in enumerate(zip(qs,truth)):
  original=decode.render(q,'dmv11',spec,i,t);sql=rewrite(original['sql']);groups={table:[expr for col,expr in clauses(original['sql']) if OWNER[col]==table] for table in COLS}
  emit(f,{'query_id':f'{i:06d}','source_index':i,'sql':sql,'sql_sha256':hashlib.sha256(sql.encode()).hexdigest(),'original_sql':original['sql'],'original_sql_sha256':original['sql_sha256'],'truth':original['truth_rows'],'predicate_groups':groups})
write_json(ROOT/'evidence/test-input.json',{'archive_sha256':inputs['archive_sha256'],'members':{name:inputs['members'][name] for name in parts},'occurrences':10000,'workload_sha256':sha(ROOT/'evidence/workload.jsonl.gz')})
