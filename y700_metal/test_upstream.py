#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Run selected upstream host-only suites in a fresh snapshot, no connected hardware."""
from concurrent.futures import ThreadPoolExecutor
from stage import *
names='gpu-device gpu-bandwidth-votes gpu-opp-policy gpu-hang-recovery metal-hazards metal-retirement metal-notifications metal-coded-variants'.split()
def run(name):
    with tempfile.TemporaryDirectory(dir=stage) as out:
        cmd=commands[name]
        if sys.platform.startswith('linux'):
            cmd=cmd.replace('c++ ','c++ -no-pie ')
        p=sp.run(['bash','-euo','pipefail','-c',cmd],env=dict(os.environ,OUT=out),cwd=src,
                 stdout=sp.PIPE,stderr=sp.STDOUT,text=True,timeout=180)
        (stage/(name+'.log')).write_text(p.stdout)
        print('FAIL' if p.returncode else 'PASS',name,p.stdout.strip()[-200:],flush=True)
        return p.returncode==0
if __name__=='__main__':
    check_upstream()
    stage.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=stage) as tmp:
        src=Path(tmp)
        with sp.Popen(['git','-c','safe.directory='+str(up),'-C',up,'archive',rev],stdout=sp.PIPE) as stream:
            sp.run(['tar','-xf','-','-C',src],stdin=stream.stdout,check=True)
        assert not stream.returncode
        commands={item['name']:item['run'] for item in tomllib.loads((src/'tests/host-tests.toml').read_text())['test'] if item['name'] in names}
        with ThreadPoolExecutor(max_workers=4) as ex:
            results=list(ex.map(run,names))
        assert all(results)
        print('PASS all',len(names),'Metal/GPU host suites')
