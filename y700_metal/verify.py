#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the actual candidate against release binaries, the Project volume and the Y700 base."""
from stage import *
from packed_ramdisk import logical_hash, regions, split
import plistlib
check()
out=here/'candidate'
manifest=json.loads((out/'manifest.json').read_bytes())
f=out/'BOOT.BIN'
assert manifest['boot']==sha(f)==sha(work/'BOOT.BIN')
assert manifest['upstream']==rev
b=f.read_bytes()
kc,dt,rd,tc=struct.unpack_from('<4I',b)
assert manifest['config']==[kc,dt,rd,tc]
assert 1040+kc+dt+rd+tc==len(b)==167441696
kernel=b[1040:1040+kc]
tree=b[1040+kc:1040+kc+dt]
disk,project=split(b[1040+kc+dt:-tc])
assert kernel==(work/'kernelcollection-persistent.bin').read_bytes()
assert sha(stock/'builder/out/k27/kernel.macho')==sha(work/'builder/out/k27/kernel.macho')
assert b'0.15.0' in tree and rev[:12].encode() in tree
assert disk==(vol/'scratch-disk.img').read_bytes()
assert project==(proj/'scratch-project.img').read_bytes()
assert logical_hash(*regions(project))==sha(proj/'project.img')
assert b[-tc:]==(proj/'graphics.trustcache').read_bytes()
assert hashlib.sha256(kernel).hexdigest()==manifest['kernel']
assert sha(proj/'scratch-project.img')==manifest['project'] and sha(proj/'graphics.trustcache')==manifest['trust']
assert manifest['disk_bytes']==regions(disk)[0]==regions((vol/'scratch-disk.img').read_bytes())[0]
print('PASS exact Y700 length, release kernel, disk geometry, Project logical image and trust cache')
raw=(proj/'project.img').read_bytes()
graphics=stock/'graphics/TurnipMetal.bundle/Contents'
assert plistlib.loads((graphics/'Info.plist').read_bytes())['CFBundleExecutable']=='TurnipMetal'
files=[p for p in graphics.rglob('*') if p.is_file()]
assert len(files)==5
for item in files:
    assert raw.count(item.read_bytes())==1,item
assert raw.count(zap_path().read_bytes())==1
assert b'0.15.0\ncommit='+rev[:12].encode()+b'\n' in raw
for f in ('NativeAdrenoMetal','libvulkan_freedreno.dylib'):
    assert (core/'graphics/NativeAdrenoMetal.bundle/Contents/MacOS'/f).read_bytes() not in raw
assert b'TurnipMetalDevice' in kernel and b'NativeAdrenoMetalDevice' not in kernel
print('PASS TurnipMetal.bundle (all 5 files), compiler, version, board ZAP and accelerator personality')
args=set(manifest['boot_args'])
for tok in ('native-gop-display-builtin=1','sm8750-dpu=2','sm8750-dpu-flip=4','native-gop-display-flip=1',
            'sm8750-dpu-cold=0','sm8750-dpu-sleep-scanout=1','sm8750-gpu=2',
            'sm8750-gpu-suspend=1','sm8750-usb-shell=0','sm8750-usb-hid=0'):
    assert tok in args and tok.encode() in b[16:1040]+tree,tok
assert not args.intersection({'yl=1','ygd=8','ygu=1','sm8750-gpu-cohtest=1'})
d=work/'native-kexts/Sm8750Dpu'
gop=work/'native-kexts/NativeGopDisplay'
def disasm(f):
    asm=sp.check_output(['llvm-objdump','-dr','--no-show-raw-insn',f],text=True)
    return {int(m[1],16):m[2].split(';')[0].strip().replace('\t',' ') for m in
      (re.match(r'^\s+([0-9a-f]{1,6}):\s+(.+)$',line) for line in asm.splitlines()) if m}
import re
def targets(f):
    text=sp.check_output(['llvm-objdump','-r',f],text=True)
    return {int(row[0],16):row[2] for row in map(str.split,text.splitlines()) if len(row)==3 and row[1]=='ARM64_RELOC_BRANCH26'}
t=targets(gop/'NativeGopDisplay.o')
assert t[0x384c]=='_y700_setup_timings' and t[0x12668]=='_y700_get_timing_attributes_gated'
assert t[0x12724]=='_y700_set_digital_out_mode'
t=targets(d/'Sm8750Dpu.o')
assert t[0xb84]=='_y700_dpu_vsync_or_refresh' and t[0x7004]=='_y700_enable_flip'
g=disasm(gop/'NativeGopDisplay.o')
assert '0x3890' in g[0x3850]
assert g[0x3838]=='mov x27, x0' and g[0x383c]=='mov x0, x22'
p=disasm(d/'Sm8750Dpu.o')
for addr in [0x1c,0x5b24]:
    assert p[addr]=='mov w2, #0x3500' and p[addr+4]=='movk w2, #0xc, lsl #16'
assert p[0x7c74]=='mov w28, #0x1dc0'
flip=disasm(d/'DpuFlip.o')
for pc,n in [(0xedc,1904),(0xee8,3040),(0x2cd4,7616),(0x3c44,3),(0x9e0c,1904),(0xb308,7616)]:
    assert flip[pc].endswith('#'+hex(n)),(hex(pc),flip[pc])
for pc in (0x1664,0x16a8,0x1718,0x172c,0x17ac,0x17bc,0xaee8,0xaf00,0xaf28,0xb010,0xb024,0xb05c,0xb2f8,0xb374):
    assert flip[pc].startswith('udiv '),flip[pc]
print('PASS arm64e timing and flip entry points, both bandwidth votes, geometry and scaler divisors')
sp.run([core/'prebuilt-host-tools/apfsck',proj/'project.img'],check=True)
sp.run([sys.executable,root/'analysis_y700/verify_touch.py',out/'BOOT.BIN'],check=True)
print('PASS APFS and touch checks, candidate SHA256',manifest['boot'])
