#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Rebuild kernel collection with the 0.15.0 GPU, DPU, thermal and video stack."""
from stage import *
import runpy
import display
k=work/'native-kexts'
# These have Y700-specific firmware, wiring, controls or command names.
legacy={'ErhaiAdsp','ErhaiAudio','ErhaiAudioOutput','ErhaiBacklight',
        'ErhaiButtons','ErhaiPower','ErhaiTouch','NativeRamBlock','Sm8750Bluetooth',
        'Sm8750Dwc3','Sm8750UsbHost','Sm8750Policy','Sm8750Wifi','Sm8750WifiEthernet'}
excluded={'ErhaiPump','ErhaiPenCharger','ErhaiKeyboard','Sm8750Camera','Sm8750Dp'}
def link():
    check()
    work.mkdir(exist_ok=True,parents=True)
    for folder in ('boot-inputs','driver-inputs'):
        shutil.copytree(old/folder,work/folder,dirs_exist_ok=True)
    for folder in ('persistent-kexts','builder'):
        shutil.copytree(stock/folder,work/folder,dirs_exist_ok=True)
    shutil.copyfile(old/'erhai-esp.fd',work/'erhai-esp.fd')
    coll=up/'tools/build-support/collection.py'
    fn=runpy.run_path(str(coll))['main']
    g=fn.__globals__
    names=[name for name in g['MODULES'] if name not in excluded]
    assert not legacy-set(names)
    assert set(names)-{'NativeUfs'}=={f.stem for f in (old/'native-kexts').glob('*.json')}-excluded
    # Preserve proven provider order where Y700 hooks depend on it.
    pinned=runpy.run_path(str(board/'tools/build-support/collection.py'))['MODULES']
    modules=list(pinned)
    at=modules.index('ErhaiAdsp')+1
    modules[at:at]=['ErhaiAudio','ErhaiAudioOutput','ErhaiBacklight','Sm8750Dpu','Sm8750Torch','Sm8750Sensors']
    assert set(modules)==set(names)
    g['MODULES']=tuple(modules)
    k.mkdir(exist_ok=True)
    for name in names:
        if name=='NativeUfs':
            assert (work/'persistent-kexts/NativeUfs.json').is_file()
            continue
        src=(old if name in legacy else stock)/'native-kexts'
        if (src/name).is_dir():
            shutil.copytree(src/name,k/name,dirs_exist_ok=True)
        else:
            assert 'objects' not in json.loads((src/(name+'.json')).read_bytes())
        shutil.copyfile(src/(name+'.json'),k/(name+'.json'))
    # v0.15 now uses the actual USB audio clock provider. Keep only the existing
    # account compatibility objects from the Y700 base in the new platform module.
    platform=k/'ARMPlatformStandIn'
    for name in ('KeyStoreStandIn.o','Y700Aks.o'):
        shutil.copyfile(old/'native-kexts/ARMPlatformStandIn'/name,platform/name)
    listing=platform/'objects.json'
    mods=json.loads(listing.read_text())+['/build/native-kexts/ARMPlatformStandIn/Y700Aks.o']
    assert mods==json.loads((old/'native-kexts/ARMPlatformStandIn/objects.json').read_text())
    listing.write_text(json.dumps(mods))
    # Same upstream firmware table object. Use this tablet's validated firmware and digest.
    original=bytes.fromhex('06ae284fff4c953bdd0da2e628a28d531cfa6503e6a982fcbc3b7f75cc6b3746')
    fw=zap_path()
    for p in (Path('VendorFirmware.o'),Path('coalesced/VendorFirmware.o')):
        f=k/'Sm8750Gpu'/p
        raw=f.read_bytes()
        assert raw.count(original)==1
        new=raw.replace(original,bytes.fromhex(sha(fw)))
        assert new==(old/'native-kexts/Sm8750Gpu'/p).read_bytes()
        f.write_bytes(new)
    assert 'TurnipMetalDevice' in (k/'Sm8750Gpu.json').read_text()
    display.display()
    print('v0.15.0 modules:',sorted(set(names)-legacy))
    sys.argv=[str(coll),str(work),'--persistent-data']
    fn()
    print('PASS kernel collection',sha(work/'kernelcollection-persistent.bin'))
if __name__=='__main__':link()
