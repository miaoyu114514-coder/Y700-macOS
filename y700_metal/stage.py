#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Isolated build of the TB322FU port on top of the 0.15.0 release."""
import json,hashlib,os,sys,subprocess as sp,shutil,struct,tomllib,tarfile,tempfile,runpy
from pathlib import Path

here=Path(__file__).resolve().parent
root=here.parent
up=Path(os.environ.get('Y700_UPSTREAM',root/'inputs/upstream-v015')).resolve()
rev='c5dee36fa8637bc6b558168fc0609f5ae8750547'
port=Path(os.environ.get('Y700_STAGE','/root/y700-port')).resolve()
stage=Path(os.environ.get('Y700_METAL_STAGE',port/'metal-v015')).resolve()
stock=stage/'pb'
work=stage/'build'
proj=stage/'project'
old=port/'y700_sdhc'
baseline=port/'apps/volume'
core=Path('/root/y700-build')
vol=core/'desktop/volumes'
board=root/'y700-macos'
sys.path.insert(0,str(board/'image'))
os.environ.update(APFS_PREBUILT_DIR=str(core/'prebuilt-host-tools'), APFS_GUEST_ROOT=str(vol/'tools/guest-6.14.0-29-generic'), PYTHONDONTWRITEBYTECODE='1')
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
def check_upstream():
    if not __debug__:raise RuntimeError('Assertions required')
    assert sp.check_output(['git','-c','safe.directory='+str(up),'-C',up,'rev-parse','HEAD'],text=True).strip()==rev

def check():
    check_upstream()
    if stage in (root,port) or any(stage.is_relative_to(p) for p in (old,core,baseline,up,board)):
        raise ValueError('Use a separate Y700_METAL_STAGE directory')
    # Check the local board build and all its linked components. The Project
    # timestamp, disk size and ADT seed vary between builds.
    base=(old/'BOOT.BIN').read_bytes()
    assert base==(root/'y700_sdhc/candidate/BOOT.BIN').read_bytes()
    n,dt,rd,tc=struct.unpack_from('<4I',base)
    assert 1040+n+dt+rd+tc==len(base)
    assert base[1040:1040+n]==(old/'kernelcollection-persistent.bin').read_bytes()
    assert base[1040+n+dt:]==((vol/'scratch-disk.img').read_bytes()+
        (baseline/'scratch-project.img').read_bytes()+(baseline/'graphics.trustcache').read_bytes())
    assert all(tag in base for tag in (b'Y700DPU:',b'Y700Sdhc:',b'Y700Power: short press'))

def zap_path():
    recipe=tomllib.loads((baseline/'recipe.toml').read_text())
    firmware,=[Path(e['source']) for e in recipe['file'] if e['path']=='Library/Firmware/Adreno830/gen80000_zap.mbn']
    assert firmware.stat().st_size==12088
    return firmware

def prepare(source):
    check()
    stock.mkdir(parents=True,exist_ok=True)
    for part,digest in [('kernel','394b57866975861e43fa8857f1cc5cb7e167cb9c5df83a6045e457634c0410e5'),
                        ('userland','4a2b8e592b0c227a7bf48e66085403780bc18ba499a8afbd56e7e35d4e2e61c9')]:
        archive=source/f'erhai-prebuilt-{part}.tar.zst'
        assert sha(archive)==digest
        with sp.Popen(['zstd','-dc',archive],stdout=sp.PIPE) as p,tarfile.open(fileobj=p.stdout,mode='r|') as t:
            for member in t:
                assert member.isfile() or member.isdir()
                t.extract(member,stock,filter='data')
        assert p.returncode==0
    print('PASS v0.15.0 source and both release archives')
def project():
    check()
    proj.mkdir(parents=True,exist_ok=True)
    recipe=proj/'recipe.toml'
    orig=(baseline/'recipe.toml').read_text()
    before=tomllib.loads(orig)['file']
    data=orig
    os.environ['PROJECT_REVISION']=rev[:12]
    identity=Path(tempfile.mkdtemp(dir=stage,prefix='release-'))/'identity'
    runpy.run_path(str(up/'tools/project_identity.py'))['stage'](identity)
    for f in ('VERSION','NOTICE'):
        sub=Path('Library/Application Support/onepluspad-2pro-macos')/f
        assert (identity/sub).is_file()
        data=data.replace(str(core/'desktop/identity'/sub),str(identity/sub))
    for src,dest in [('MacOS/NativeAdrenoMetal','MacOS/TurnipMetal'), ('MacOS/libvulkan_freedreno.dylib','Resources/libAdrenoCompiler.dylib'), ('Resources/gpu-build.json','Resources/compiler.identity'), ('NativeAdrenoMetal.bundle','TurnipMetal.bundle')]:
        data=data.replace(src,dest)
    for name in ['graphics/', 'utilities/install/usr/local/bin/erhai-bench','utilities/install/System/Library/Video/Plug-Ins/Sm8750VideoService.bundle/']:
        data=data.replace(str(core)+'/'+name,str(stock)+'/'+name)
    data=data.replace('Resources/libAdrenoCompiler.dylib"\n"volume" = "Project"\n"mode" = 420','Resources/libAdrenoCompiler.dylib"\n"volume" = "Project"\n"mode" = 493')
    after=tomllib.loads(data)['file']
    changes=[b['path'] for a,b in zip(before,after,strict=True) if a!=b]
    for a,b in zip(before,after,strict=True):
        if a!=b:
            assert b['volume']=='Project' and Path(b['source']).is_file()
            assert any(Path(b['source']).is_relative_to(parent) for parent in (stock,identity))
    assert sum('TurnipMetal.bundle/' in p for p in changes)==5
    assert 'NativeAdrenoMetal.bundle' not in data and 'libvulkan_freedreno.dylib' not in data
    recipe.write_text(data)
    recipe.chmod(0o600)
    sp.run([sys.executable,board/'image/build_volumes.py','Project',vol/'apple',proj,'--recipe',recipe],check=True)
    (proj/'changes.json').write_text(json.dumps(changes,indent=2))
    shutil.copyfile(proj/'scratch-project.img',proj/'minimal.img')
    print('PASS rebuilt fresh Project',len(changes),'updated entries', (proj/'minimal.img').stat().st_size)
def pad(length):
    """Represent omitted zero pages explicitly to fit the existing FAT file, never pad the KC or trust cache."""
    from packed_ramdisk import regions,logical_hash
    src=(proj/'minimal.img').read_bytes()
    size,runs=regions(src)
    gap=length-len(src)
    assert gap>=0 and gap%16==0,(gap,length,len(src))
    pages={pos+i:buf[i:i+4096] for pos,buf in runs for i in range(0,len(buf),4096)}
    # Choose the fewest extra extents that can represent this exact byte length.
    for pad in range(gap//4096,-1,-1):
        count=len(runs)+(gap-pad*4096)//16
        if len(pages)+pad>size//4096 or count>min(len(pages)+pad,65536):continue
        extra=[i for i in range(0,size,4096) if i not in pages][:pad]
        idx=sorted([*pages,*extra])
        parts=[[int(pos),4096] for j,pos in enumerate(idx) if not j or pos!=idx[j-1]+4096]
        if len(parts)<=count:break
    else:raise ValueError('no lossless packing for selected size')
    ext=[]
    split=count-len(parts)
    for pos in idx:
        if ext and ext[-1][0]+ext[-1][1]==pos:
            if not split:
                ext[-1][1]+=4096
                continue
            split-=1
        ext.append([pos,4096])
    assert len(ext)==count
    out=src[:24]+struct.pack('<Q',count)+b''.join(struct.pack('<QQ',*e) for e in ext)+b''.join(pages.get(i,bytes(4096)) for i in idx)
    assert len(out)==length and logical_hash(*regions(out))==logical_hash(size,runs)
    (proj/'scratch-project.img').write_bytes(out)
    print('PASS packed Project retains all logical pages',length,count)
def scan():
    import trust_gate
    scanner=trust_gate.prepare_scanner(proj)
    inventory=trust_gate.scan(vol/'disk.img',vol/'scratch-disk.img',proj,scanner,root_inventory=vol/'root-inventory.json',project_image=proj/'scratch-project.img')
    trust=trust_gate.make_trust(inventory['records'],(vol/'apple.trustcache').read_bytes())
    (proj/'graphics.trustcache').write_bytes(trust)
    def rows(d):
        return {json.dumps(x,sort_keys=True) for x in d['records']}
    a=rows(json.loads((baseline/'inventory.json').read_bytes()))
    b=rows(inventory)
    diff={json.loads(x)['path'] for x in a^b}
    paths=[json.loads(r)['path'] for r in b]
    assert all('NativeAdrenoMetal.bundle' not in p for p in paths)
    for name in ('MacOS/TurnipMetal','Resources/libAdrenoCompiler.dylib'):
        assert any(p.endswith('TurnipMetal.bundle/Contents/'+name) for p in paths)
    assert all(x.startswith('/image/Project/') and ('NativeAdrenoMetal.bundle/' in x or x[15:] in json.loads((proj/'changes.json').read_text())) for x in diff),diff
    print('PASS inventory',len(b),'changed paths',sorted(diff),'trust',len(trust))
if __name__=='__main__':
    prepare(Path(sys.argv[1]) if len(sys.argv)>1 else root/'inputs/prebuilt/v0.15.0')
    project()
    scan()
