# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Board geometry overlay for the pinned v0.15.0 arm64e objects only."""
from stage import *
sys.path.insert(0,str(root/'y700_av'))
import build as avlib
# Import by explicit path when the caller is named build.py.
if not hasattr(avlib,'cc'):
    raise ImportError('y700_av/build.py required')
k=work/'native-kexts'
d=k/'Sm8750Dpu'
gop=k/'NativeGopDisplay'
refresh=root/'y700_refresh'
W,H=1904,3040
pitch=4*W
digests={
 'DpuFlip':'10c72cfa5caf07dc838a5b9b1a77514f5f7b96cccfdb909ea39d7ec3f069131f',
 'DpuSlices':'188daee203f46105a661958834f0c454a0ea3049a6e9cdd438d338d821a4c276',
 'Sm8750Dpu':'7fd4e605b04a7f77fab13ce585e516ff214c4f75bd6189bfe3e12be6d06fdb4d',
 'NativeGopDisplay':'28a584ffedfe17d90c3453a74f073a30fa632389832440368eaa1e8655a8a855'}

class Panel:
    def __init__(self,path):
        self.path=path
        self.sha=digests[path.stem]
        assert sha(path)==self.sha,path
        self.raw=path.read_bytes()
        self.loc=struct.unpack_from('<I',self.raw,dict(avlib.commands(self.raw))[25]+72+48)[0]
        self.words={}
        self.asm={}
    def word(self,addr):
        return struct.unpack_from('<I',self.raw,self.loc+addr)[0]
    def replace(self,addr,new):
        assert addr not in self.words,hex(addr)
        self.words[addr]=(self.word(addr),new)
    def imm(self,old,new,addresses):
        for s in addresses.split():
            a=int(s,16)
            w=self.word(a)
            if w & 0x7fe00000 == 0x52800000: bits,shift=16,5
            elif w & 0x7fc00000 in (0x71000000,0x51000000):bits,shift=12,10
            else:raise AssertionError((s,hex(w)))
            mask=(1<<bits)-1
            assert (w>>shift)&mask==old and 0<=new<=mask,(s,old)
            self.replace(a,w&~(mask<<shift)|new<<shift)
    def literal(self,old,new,addresses):
        for s in addresses.split():
            a=int(s,16)
            assert self.word(a)==old,(s,hex(self.word(a)))
            self.replace(a,new)
    def seq(self,addr,*code):
        for op in code:
            assert addr not in self.asm
            self.asm[addr]=op
            addr+=4
    def finish(self,calls=None):
        if self.asm:
            f=work/(self.path.stem+'-geometry')
            f.with_suffix('.s').write_text('\n'.join(self.asm.values())+'\n')
            avlib.run('llvm-mc','-triple=aarch64','-filetype=obj',f.with_suffix('.s'),'-o',f.with_suffix('.o'))
            avlib.run('llvm-objcopy','-j','.text','-O','binary',f.with_suffix('.o'),f.with_suffix('.bin'))
            for a,(w,) in zip(self.asm,struct.iter_unpack('<I',f.with_suffix('.bin').read_bytes()),strict=True):
                self.replace(a,w)
        avlib.patch(self.path,self.sha,self.words,calls)
        (work/(self.path.stem+'.changes')).write_text(''.join(f'{a:x} {x:08x} -> {y:08x} {self.asm.get(a,"")}\n' for a,(x,y) in sorted(self.words.items())))
        print('PASS geometry',self.path.name,len(self.words))

def flip():
    p=Panel(d/'DpuFlip.o')
    # Source bounds, scaling, cursor and readback for the two 952-wide VIG paths.
    p.imm(3392,W,'edc f90 1530 16d0 34b0 9dc4 9dc8 a6a0 a718 a964 aed0 b258 ee18')
    p.imm(3391,W-1,'1684 1704 70b0 aa18 af48')
    p.imm(2400,H,'ee8 1008 1538 16e0 9dd0 9dd4 a6b0 a724 a8e0 a96c afa0 b000 b034 b0dc b6d8 bbb4 edf8')
    p.imm(2399,H-1,'16bc 1788 70c0 afdc b078')
    p.imm(2401,H+1,'34bc')
    p.imm(13568,pitch,'2cd4 b308 b384 edd4')
    p.imm(15,3,'3c44')
    p.imm(1696,W,'9df8 9e08 9e0c 9e3c 9e4c 9e50 9e60 9e80 9e84')
    p.literal(3392,W,'10d50 10d84 10db4 10dc8 10df4 10ea8 10ec8 11718 1173c')
    p.literal(2400,H,'10d54 10d90 10db8 10dcc 10df8 10eac 10ecc 1171c 11740')
    p.literal(13568,pitch,'10d44 10d74 10d98 10de4 10ee4 10ef4 10efc 10f04 11708 1172c')
    p.literal(0xfc8d4000,0xfc800000+64*pitch,'10de0')
    # The new scaler uses 64-bit Q21 phase steps as well as 32-bit crop ratios.
    for a,r,x,y in [(0x1654,12,10,10),(0xaf18,17,10,10)]:
        p.seq(a,f'mov x{r}, #{W}','nop','nop','nop',f'udiv x{x},x{y},x{r}','nop')
    p.seq(0x1698,f'mov x15, #{H}','nop','nop','nop','udiv x12,x12,x15')
    p.seq(0xb040,f'mov x4, #{H}','nop','nop','nop')
    p.seq(0xb05c,'udiv x2,x5,x4')
    p.seq(0x16d4,f'mov w16, #{W}','nop')
    p.seq(0x16e4,f'mov w1, #{H}','nop')
    p.seq(0x1718,'udiv w3,w3,w16','nop','nop')
    p.seq(0x172c,'udiv w5,w5,w16','nop','nop')
    p.seq(0x17ac,'udiv w4,w4,w1','nop')
    p.seq(0x17bc,'udiv w5,w5,w1','nop')
    p.seq(0xaee4,f'mov w14, #{W}','udiv w3,w10,w14','nop','nop','nop')
    p.seq(0xaf00,'udiv w10,w10,w14','nop','nop')
    p.seq(0xb00c,f'mov w6, #{H}','udiv w7,w4,w6','nop','nop')
    p.seq(0xb024,'udiv w4,w4,w6','nop')
    for a in (0xb2f4,0xb370):
        p.seq(a,f'mov w13, #{pitch}','udiv w12,w11,w13','nop','nop','nop')
    p.finish()

def timings():
    p=Panel(gop/'NativeGopDisplay.o')
    p.imm(3392,W,'f698 f904')
    p.imm(2400,H,'f6a4 f908')
    # Keep the upstream temporary's release and the failure path. Emit a complete
    # ordered timing array from one call, without appending a second default.
    p.seq(0x3838,'mov x27,x0','mov x0,x22','mov x1,x20','mov x2,x19','nop')
    p.literal(0xf94002d0,0x14000010,'3850')
    hooks=[(0x126c0,0x12668,'y700_get_timing_attributes_gated'),(0x1286c,0x12724,'y700_set_digital_out_mode')]
    for src,dst,name in hooks:
        assert p.word(src)==0x94000000
        p.replace(dst,0x14000000)
    p.finish({0x384c:'y700_setup_timings',**{src:name for src,_,name in hooks}})
    b=bytearray(p.path.read_bytes())
    section=dict(avlib.commands(b))[25]+72
    off,count=struct.unpack_from('<II',b,section+56)
    rels=list(struct.iter_unpack('<II',b[off:off+count*8]))
    for src,dst,name in hooks:
        ix,=[i for i,(pc,info) in enumerate(rels) if pc==src and info>>24==0x2d]
        rels[ix]=(dst,rels[ix][1])
        struct.pack_into('<I',b,p.loc+src,0xd503201f)
    for i,item in enumerate(sorted(rels,key=lambda r:-r[0])):
        struct.pack_into('<II',b,off+8*i,*item)
    # The AW99706A service in the existing board port listens to y7bl.
    assert b.count(b'erhai-backlight\0')==1
    b=b.replace(b'erhai-backlight\0',b'y7bl'.ljust(16,b'\0'))
    p.path.write_bytes(b)
    rel=sp.check_output(['llvm-objdump','-r',p.path],text=True)
    for _,dst,name in hooks+[(0,0x384c,'y700_setup_timings')]:
        assert any(line.split()==[f'{dst:016x}','ARM64_RELOC_BRANCH26','_'+name] for line in rel.splitlines())

def display():
    avlib.W, avlib.K=work,k
    src=up/'drivers/soc/display/Sm8750Dpu'
    avlib.run(sys.executable,src.parent/'dpu/board-header.py',board/'boards/erhai/board.toml',work/'ErhaiDpuBoard.h')
    avlib.run('c++','-std=c++20','-DHOST_TEST','-I',work,'-I',src,root/'y700_display/board.cpp','-o',work/'board_test')
    avlib.run(work/'board_test')
    flip()
    timings()
    p=Panel(d/'Sm8750Dpu.o')
    # Only the survey compares the splash stride here. At 0x1c and 0x5b24
    # the same immediate belongs to the 0x000c3500 (800000) bandwidth vote.
    p.imm(13568,pitch,'7c74')
    p.finish({0x7004:'y700_enable_flip',0xb84:'y700_dpu_vsync_or_refresh'})
    b=p.path.read_bytes()
    assert b.count(b'CSOT XN242\0')==1
    p.path.write_bytes(b.replace(b'CSOT XN242\0',b'TB322FU'.ljust(11,b'\0')))
    # Never run the XN242 cold panel sequence on this tablet.
    p=Panel(d/'DpuSlices.o')
    p.literal(0x52800074,0x52800014,'6c0')
    p.finish()
    for source,folder,name in [(root/'y700_display/board.cpp',d,'Y700Board.o'),
                               (refresh/'dpu_refresh.cpp',d,'Y700RefreshDpu.o'),
                               (here/'gop.cpp',gop,'Y700RefreshGop.o')]:
        obj=folder/name
        avlib.cc(source,obj,('-I',src,'-I',refresh,'-mgeneral-regs-only','-fno-builtin'))
        asm=sp.check_output(['llvm-objdump','-d',obj],text=True)
        assert not any('\tblr\t' in line or '\tbr\t' in line for line in asm.splitlines())
        manifest=folder/'objects.json'
        objects=json.loads(manifest.read_text())
        objects.append(f'/build/native-kexts/{folder.name}/{name}')
        manifest.write_text(json.dumps(objects))
    print('PASS TB322FU display, refresh and UBWC overlay')
