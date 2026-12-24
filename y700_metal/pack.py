#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build the board ESP payload. Never accesses hardware or changes a GPT."""
from stage import *
import re, runpy
# Import the existing WSL QEMU backend before the packer adds its image path.
import apfs_vm
assert Path(apfs_vm.__file__).resolve().parent==board/'image'
boot=up/'tools/boot-build-kc.py'
kc=work/'kernelcollection-persistent.bin'
original=old/'BOOT.BIN'
target=work/'BOOT.BIN'
trust=proj/'graphics.trustcache'
image=proj/'scratch-project.img'
def args():
    # Preserve all non-graphics board options, retire the bridge/old GPU options.
    b=original.read_bytes()
    n,dt=struct.unpack_from('<II',b)
    tree=b[1040+n:1040+n+dt]
    tail,=re.findall(rb'erhai-boot-guard-exec=WindowServer [ -~]+?project-image=1',tree)
    tokens=(b[16:1040].split(b'\0',1)[0]+b' '+tail).decode().split()
    retire={'ygu','sm8750-gpu-mem','sm8750-gpu-idle','ygd','sm8750-gpu-cohtest','yl'}
    rename={'ygw':'sm8750-gpu-mem-ws-reserve-mib','yg':'native-gop-display-builtin',
            'yf':'sm8750-dpu-flip','ys':'sm8750-dpu-sleep-scanout','yvv':'sm8750-video-vt'}
    out=[]
    for tok in tokens:
        key,eq,val=tok.partition('=')
        if key in retire:continue
        if key in ('sm8750-usb-shell','sm8750-usb-hid'):val='0'
        out.append(rename.get(key,key)+eq+val)
    out.extend(['native-gop-display-flip=1','sm8750-dpu-cold=0'])
    assert len(out)==len(set(x.partition('=')[0] for x in out))
    return out
def generate(tokens):
    os.environ['PROJECT_REVISION']=rev[:12]
    src=work/'boot-inputs'
    layout=json.loads((vol/'disk.json').read_bytes())
    uuid=next(v['uuid'] for v in layout['main']['volumes'] if v['role']==1)
    argv=[boot,'--kc',kc,'--dtb',src/'erhai-abl.dtb','--fd',work/'erhai-esp.fd',
          '--abl-splash-region','--shim',src/'esp-shim.bin','--board-dtb',src/'erhai-hw.dtb',
          '--esp-bundle',target,'--output',work/'boot-esp-persistent.img',
          '--data-seed',vol/'scratch-disk.img','--project-image',image,'--trust-cache',trust,
          '--root-image',vol/'disk.img','--root-volume-uuid',uuid,
          '--trust-inventory',proj/'inventory.json','--boot-args',' '.join(tokens)]
    main=runpy.run_path(str(boot))['main']
    main.__globals__['BOARD']=board/'boards/erhai'
    sys.argv=list(map(str,argv))
    main()
def rearrange(tokens,size):
    split=runpy.run_path(str(boot))['split_boot_args']
    # Only reorder kernel-only options, keeping the user-visible options first.
    current=split(' '.join(tokens))[1]
    for i in range(15,len(tokens)):
        for j in range(15,len(tokens)):
            t=tokens.copy()
            t.insert(i,t.pop(j))
            tail=split(' '.join(t))[1]
            if len(tail)%16==(len(current)+size)%16:return t
    raise RuntimeError('No aligned boot argument split')
def pack():
    check()
    tokens=args()
    if sha(image)!=sha(proj/'minimal.img'):
        shutil.copyfile(proj/'minimal.img',image)
        scan()
    generate(tokens)
    for attempt in range(4):
        gap=original.stat().st_size-target.stat().st_size
        print('BOOT.BIN remaining bytes',gap)
        if gap%16==0:break
        tokens=rearrange(tokens,gap)
        generate(tokens)
    assert gap>=0 and gap%16==0
    pad(image.stat().st_size+gap)
    scan()
    generate(tokens)
    b=target.read_bytes()
    a=original.read_bytes()
    assert len(b)==len(a)==167441696
    n,dt,rd,tc=struct.unpack_from('<4I',b)
    assert n+dt+rd+tc+1040==len(b)
    head,tail=runpy.run_path(str(boot))['split_boot_args'](' '.join(tokens))
    assert head==b[16:1040].rstrip(b'\0') and len(head)<896
    tree=b[1040+n:1040+n+dt]
    assert tail.encode() in tree and b'0.15.0' in tree and rev[:12].encode() in tree
    assert kc.read_bytes()==b[1040:1040+n]
    assert b[1040+n+dt:]==(vol/'scratch-disk.img').read_bytes()+image.read_bytes()+trust.read_bytes()
    offset=1040+n+dt
    assert b[offset:offset+8]==b'DBRDISK1'
    diskbytes=struct.unpack_from('<Q',b,offset+16)[0]
    assert diskbytes==struct.unpack_from('<Q',(vol/'scratch-disk.img').read_bytes(),16)[0]
    for tag in (b'TurnipMetalDevice',b'Y700BL:',b'Y700Amp:',b'Y700 UCSI: mux',b'Y700DPU:',b'Y700Power: short press',
                b'Y700Native: auxiliary',b'Y700Refresh:',b'Y700RefreshDPU:',b'Sm8750DpuSetRefreshHz',
                b'Y700Sdhc:',b'Y700Aks: empty-password',b'ADC1/ADC2 and DEC0/DEC1 active',
                b'org.erhai.driver.Sm8750Sensors',b'org.erhai.driver.Sm8750Torch',b'Y700ActiveRefreshHz'):
        assert tag in b,tag
    sp.run([sys.executable,root/'analysis_y700/verify_touch.py',target],check=True)
    out=here/'candidate'
    out.mkdir(exist_ok=True)
    shutil.copyfile(target,out/'BOOT.BIN')
    assert sha(out/'BOOT.BIN')==sha(target)
    (out/'BOOT.BIN.sha256').write_text(sha(target)+'  BOOT.BIN\n')
    info=dict(upstream=rev,boot=sha(target),kernel=sha(kc),disk_bytes=diskbytes,
              config=[n,dt,rd,tc],project=sha(image),trust=sha(trust),boot_args=tokens)
    (out/'manifest.json').write_text(json.dumps(info,indent=2)+'\n')
    print('PASS board payload',len(b),info['config'],sha(target))
if __name__=='__main__':pack()
