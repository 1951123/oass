"""Capture this S1 installation without starting PostgreSQL or using an old build hash."""
import argparse,json,shlex,subprocess
from pathlib import Path
from common import sha,write

def capture(install,patch,official_commit,out):
 binary=(install/'bin/postgres').resolve();pg_config=install/'bin/pg_config'
 def run(*args):return subprocess.check_output([str(x) for x in args],text=True).strip()
 version=run(binary,'--version');assert version=='postgres (PostgreSQL) 16.14',version
 result={'official_postgresql_commit':official_commit,'patch_sha256':sha(patch),
  'postgres_binary_path':str(binary),'postgres_binary_sha256':sha(binary),'postgres_version':version,
  'configure_flags':shlex.split(run(pg_config,'--configure')),
  'compiler':run(pg_config,'--cc'),'compiler_flags':run(pg_config,'--cflags'),
  'compiler_note':'compiler command recorded by this installed pg_config; not a claim about the current compiler version'}
 write(out,result);return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--install',type=Path,required=True);p.add_argument('--patch',type=Path,required=True);p.add_argument('--official-commit',required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();capture(a.install,a.patch,a.official_commit,a.out)
