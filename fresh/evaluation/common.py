"""Small standalone S2 artifact helpers; no private package imports."""
import gzip,hashlib,json,os
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def sha(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def write(path,value):
 path=Path(path);tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n');os.replace(tmp,path)
def rows(path):
 with gzip.open(path,'rt') as f:
  for line in f:yield json.loads(line)
def emit(f,value):f.write(json.dumps(value,separators=(',',':'),allow_nan=False)+'\n')
