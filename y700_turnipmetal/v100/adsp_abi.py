#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Pair Y700's ADSP carveout with the three-argument RPMh provider in 26C91."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[2]
BOARD = ROOT / 'y700-macos/boards/erhai/board.toml'
SOURCE = Path('drivers/soc/power/Sm8750Power/Sm8750Adsp.cpp')
HEADER = SOURCE.with_name('ErhaiAdspBoard.h')
MODULE = Path('native-kexts/ErhaiAdsp')
OBJECT = MODULE / 'Sm8750Adsp.o'
PROXY = '_sm8750_rpmh_proxy_arc'

# The symbol name did not change when XNU added the voter argument. A
# successful link against the symbol alone cannot establish compatibility.
SOURCE_SHA = '5723e64ba3da57b2dca1dd8482d0ea52cd27bd1e067b07647e1e45aed5e5fed9'
KERNEL_SHA = 'a57644fd04229f524072bd34d933d569f0ecf60f35b2a8d0a3f19f8e675c1590'
LEGACY_SHA = 'fb47d03bdfb8717c92bd8158418d85c2627d860b093297f64708cfb5e1e4ff50'
UPSTREAM_SHA = '11fc917e28d1337d46fc04b5a90d229d0b955a5020327d392d06912231a98815'
Y700_SHA = '38085c0e2d620c9b358ca88487921b2bf3d60e4ce35e048056989b1e9d6bb3d8'
DP_SHA = '020e133d39002057c7fd3c87ad55199662a86393f548eb2ebb6a944622931e6c'
LIST_SHA = '3b9ba7802c24ea0b5ec6b4488c7fd5b88c98841e5eedb4cc5a964f0f7a241017'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def board_config():
    config = tomllib.loads(BOARD.read_text())
    adsp = config['adsp']
    extent = [adsp['image_base'], adsp['image_size']]
    require(extent == [0x9ee00000, 0x03a80000], 'unexpected Y700 ADSP image window')
    require(['adspslpi', *extent] in config['sensors']['reserved'], 'ADSP reservation mismatch')
    return adsp


def board_header():
    # Same defines as the paired drivers/soc/adsp/compile.py, using Y700 limits.
    lines = ['// SPDX-License-Identifier: BSD-2-Clause-Patent', '#pragma once']
    lines.extend(f'#define ERHAI_ADSP_{k.upper()} {v:#x}ULL' for k, v in board_config().items())
    return ('\n'.join(lines) + '\n').encode()


def source_record(soc):
    cpp = (soc / SOURCE).read_bytes()
    require(digest(cpp) == SOURCE_SHA, 'expected 1.0.1 Sm8750Adsp.cpp with voter, address and level')
    header = (soc / HEADER).read_bytes()
    require(header == board_header(), 'wrong ErhaiAdspBoard.h')
    return {str(SOURCE): SOURCE_SHA, str(HEADER): digest(header)}


def stage(soc):
    with (soc / HEADER).open('xb') as out:
        out.write(board_header())
    return source_record(soc)


def adapt(raw):
    require(digest(raw) == UPSTREAM_SHA, 'expected the original v1.0.1 Sm8750Adsp.o')
    # MOVZ W4, #imm16, LSL #16 supplies startImage's image size. Only change
    # this operand. In particular never patch the 26C62 call sites in place.
    def limit(size):
        return struct.pack('<I', 0x52a00004 | ((size >> 16) << 5))

    source = limit(0x05080000)
    require(raw.count(source) == 1, 'ambiguous ADSP size instruction')
    result = raw.replace(source, limit(board_config()['image_size']))
    require(digest(result) == Y700_SHA, 'unexpected board-adapted object')
    return result


def verify_calls(disassembly):
    instructions = [re.sub(r'\s+', ' ', line.split(':', 1)[1].strip())
                    for line in disassembly.splitlines() if re.match(r'\s*[\da-f]+:\s+', line)]
    calls = [i for i, op in enumerate(instructions) if op == 'bl ' + PROXY]
    require(len(calls) == 8, 'expected eight SoCCP RPMh calls')
    releases = 0
    for i in calls:
        args = instructions[i-5:i]
        require('mov w0, #0x33' in args[-2:], 'missing SoCCP voter 51 in w0')
        require(any(op.startswith('ldr w1, [') for op in args), 'missing ARC address in w1')
        require(any(op.startswith(('mov w2, #0x0', 'ldur w2, [x29,')) for op in args[-2:]),
                'missing level or invalid release in w2')
        releases += 'mov w2, #0x0' in args[-2:]
    require(releases == 6, 'expected two requests and six zero-level releases')
    require(instructions.count('mov w4, #0x3a80000') == 1, 'missing Y700 ADSP limit')


def regular(path):
    s = path.lstat()
    require(stat.S_ISREG(s.st_mode) and path.resolve() == path, 'not a direct file: ' + str(path))
    return path


def run(*cmd):
    return subprocess.check_output(cmd, text=True)


def verify_inputs(build, prebuilt):
    kernel = regular(build / 'builder/out/k27/kernel.macho')
    require(digest(kernel.read_bytes()) == KERNEL_SHA, 'expected v1.0.1 kernel.macho for 26C91')
    listing = MODULE / 'objects.json'
    members = regular(prebuilt / listing).read_bytes()
    require(digest(members) == LIST_SHA, 'unexpected ErhaiAdsp object list')
    siblings = {MODULE / Path(s).name for s in json.loads(members)} - {OBJECT}
    for rel in (listing, MODULE.with_suffix('.json'), *sorted(siblings)):
        require(regular(build / rel).read_bytes() == regular(prebuilt / rel).read_bytes(),
                'mismatched ADSP input: ' + str(rel))
    # The public prebuilt set also includes the optional DP consumer. Never
    # assume that a second legacy object is safe merely because it links.
    objects = sorted(regular(f) for d in ('native-kexts', 'persistent-kexts')
                     for f in (build / d).rglob('*.o'))
    nm = os.environ.get('LLVM_NM', 'llvm-nm')
    callers = set()
    for i in range(0, len(objects), 128):
        listing = run(nm, '-A', '-u', *objects[i:i+128])
        for line in listing.splitlines():
            if line.rstrip().endswith(PROXY):
                match = re.fullmatch(r'(.+\.o):\s+(?:U\s+)?' + PROXY, line.rstrip())
                require(match, 'cannot identify RPMh caller in llvm-nm output')
                callers.add(Path(match[1]).relative_to(build))
    dp = Path('native-kexts/Sm8750Dp/Sm8750Dp.o')
    require(callers in ({OBJECT}, {OBJECT, dp}), 'unrecognized set of RPMh proxy consumers')
    if dp in callers:
        require(digest((build / dp).read_bytes()) == DP_SHA, 'unverified DP proxy consumer')
    symbols = set(line.split()[-1] for line in run(nm, kernel).splitlines() if line.strip())
    require({PROXY, '_sm8750_cpuidle_latency_hold', '_sm8750_cpuidle_latency_release'} <= symbols,
            'missing kernel imports for ADSP')
    require(' T _qcom_smem_read32' in run(nm, build / MODULE / 'QcomSmem.o'),
            'missing QcomSmem provider')
    return len(objects)


def install(build, prebuilt, apply=False):
    """Audit a prepared build or replace just its ADSP object before linking."""
    build, prebuilt = (p.resolve(strict=True) for p in (build, prebuilt))
    require(build != prebuilt, 'use a separate build directory')
    dest = regular(build / OBJECT)
    require(dest.stat().st_nlink == 1, 'refusing a shared output object')
    old = digest(dest.read_bytes())
    require(old in (LEGACY_SHA, UPSTREAM_SHA, Y700_SHA), 'unknown ADSP input in build')
    data = adapt(regular(prebuilt / OBJECT).read_bytes())
    count = verify_inputs(build, prebuilt)
    objdump = os.environ.get('LLVM_OBJDUMP', 'llvm-objdump')
    options = ('--macho', '-d', '--no-show-raw-insn')
    if old == Y700_SHA:
        verify_calls(run(objdump, *options, dest))
    else:
        require(apply, 'unadapted ADSP object, run with --apply before linking')
        with tempfile.TemporaryDirectory(prefix='.adsp-', dir=dest.parent) as tmp:
            candidate = Path(tmp) / dest.name
            candidate.write_bytes(data)
            verify_calls(run(objdump, *options, candidate))
            require(regular(candidate).read_bytes() == data, 'candidate changed during verification')
            require(digest(regular(dest).read_bytes()) == old, 'output changed during verification')
            candidate.chmod(stat.S_IMODE(dest.stat().st_mode))
            candidate.replace(dest)
    require(regular(dest).read_bytes() == data, 'ADSP readback mismatch')
    return {'objects_checked': count, 'Sm8750Adsp.o': Y700_SHA, 'proxy_calls': 8,
            'voter': 51, 'release_level': 0, 'updated': old != Y700_SHA}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True, help='prepared 26C91 build tree')
    parser.add_argument('--prebuilt', type=Path, required=True, help='unpacked original v1.0.1 inputs')
    parser.add_argument('--apply', action='store_true', help='replace the verified working copy before linking')
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.build, args.prebuilt, args.apply), sort_keys=True))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'ADSP verification failed: {error}\n')
