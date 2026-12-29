# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Host regression tests for the 26C91 SoCCP handoff. No device or SDK inputs."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import adsp_abi as abi


def disassembly():
    code = ['mov w4, #0x3a80000']
    for i in range(8):
        level = 'mov w2, #0x0' if i < 6 else 'ldur w2, [x29, #-0x24]'
        code.extend(['nop', 'nop', 'ldr w1, [x20]', 'mov w0, #0x33', level, 'bl ' + abi.PROXY])
    return '\n'.join(f'{4*i:x}:\t{op}' for i, op in enumerate(code))


class AdspTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.build = self.root / 'work'
        self.inputs = self.root / 'prebuilt'
        self.target = self.build / abi.OBJECT
        self.original = b'upstream' + bytes.fromhex('04a1a052') + b'object'
        self.correct = b'upstream' + bytes.fromhex('0475a052') + b'object'
        self.old = b'old two-argument object'
        listing = json.dumps(['/build/' + str(abi.MODULE / name)
                              for name in ('Sm8750Adsp.o', 'QcomSmem.o')]).encode()
        for folder in (self.inputs, self.build):
            module = folder / abi.MODULE
            module.mkdir(parents=True)
            (module / 'objects.json').write_bytes(listing)
            (module / 'QcomSmem.o').write_bytes(b'smem')
            module.with_suffix('.json').write_bytes(b'descriptor')
        self.target.write_bytes(self.old)
        (self.inputs / abi.OBJECT).write_bytes(self.original)
        self.kernel = self.build / 'builder/out/k27/kernel.macho'
        self.kernel.parent.mkdir(parents=True)
        self.kernel.write_bytes(b'provider')
        hashes = patch.multiple(abi, KERNEL_SHA=abi.digest(b'provider'), LIST_SHA=abi.digest(listing),
                                UPSTREAM_SHA=abi.digest(self.original), Y700_SHA=abi.digest(self.correct),
                                LEGACY_SHA=abi.digest(self.old))
        hashes.start()
        self.addCleanup(hashes.stop)
        self.calls = disassembly()
        self.imports = f'{self.target}: {abi.PROXY}'
        tool = patch.object(abi, 'run', self.llvm)
        tool.start()
        self.addCleanup(tool.stop)

    def llvm(self, *cmd):
        if '-A' in cmd:
            return self.imports
        if cmd[-1] == self.kernel:
            return f'0 T {abi.PROXY}\n0 T _sm8750_cpuidle_latency_hold\n0 T _sm8750_cpuidle_latency_release\n'
        if cmd[-1].name == 'QcomSmem.o':
            return '0 T _qcom_smem_read32'
        self.assertIn('--macho', cmd)
        self.assertEqual(cmd[-1].read_bytes(), self.correct)
        return self.calls

    def refuse(self):
        old = self.target.read_bytes()
        with self.assertRaises(ValueError):
            abi.install(self.build, self.inputs, apply=True)
        self.assertEqual(self.target.read_bytes(), old)

    def test_source_and_board(self):
        source = self.root / abi.SOURCE
        source.parent.mkdir(parents=True)
        source.write_bytes(b'paired')
        with patch.object(abi, 'SOURCE_SHA', abi.digest(b'paired')):
            receipt = abi.stage(self.root)
            self.assertEqual(receipt, abi.source_record(self.root))
            header = self.root / abi.HEADER
            self.assertIn('ERHAI_ADSP_IMAGE_BASE 0x9ee00000ULL', header.read_text())
            self.assertIn('ERHAI_ADSP_IMAGE_SIZE 0x3a80000ULL', header.read_text())
            header.write_bytes(b'stale')
            self.assertRaises(ValueError, abi.source_record, self.root)
            header.write_bytes(abi.board_header())
            source.write_bytes(b'legacy')
            self.assertRaises(ValueError, abi.source_record, self.root)

    def test_install_and_idempotent_check(self):
        self.assertRaises(ValueError, abi.install, self.build, self.inputs)
        self.assertEqual(self.target.read_bytes(), self.old)
        for start in (self.old, self.original):
            self.target.write_bytes(start)
            self.assertTrue(abi.install(self.build, self.inputs, apply=True)['updated'])
            self.assertEqual(self.target.read_bytes(), self.correct)
            identity = self.target.stat().st_ino
            self.assertFalse(abi.install(self.build, self.inputs)['updated'])
            self.assertFalse(abi.install(self.build, self.inputs, apply=True)['updated'])
            self.assertEqual(identity, self.target.stat().st_ino)
            self.assertEqual((self.inputs / abi.OBJECT).read_bytes(), self.original)

    def test_invalid_calls_fail_before_replacement(self):
        for change in [('mov w0, #0x33', 'mov w0, #0x32'), ('ldr w1,', 'ldr w0,'),
                       ('mov w2, #0x0', 'mov w1, #-0x1'), ('mov w2, #0x0', 'ldur w2, [x29, #-0x24]'),
                       ('bl ' + abi.PROXY, 'nop'), ('#0x3a80000', '#0x5080000')]:
            with self.subTest(change=change):
                self.calls = disassembly().replace(*change, 1)
                self.refuse()

    def test_other_callers_and_missing_imports(self):
        for name in ('Unknown', 'Sm8750Dp'):
            obj = self.build / 'native-kexts' / name / (name + '.o')
            obj.parent.mkdir()
            obj.write_bytes(b'unverified')
            self.imports = f'{self.target}: {abi.PROXY}\n{obj}: {abi.PROXY}'
            self.refuse()
        self.imports = ''
        self.refuse()

    def test_mixed_versions_and_damaged_inputs(self):
        for path in (self.kernel, self.target, self.inputs / abi.OBJECT,
                     self.target.with_name('objects.json'), self.target.with_name('QcomSmem.o')):
            with self.subTest(path=path.name):
                old = path.read_bytes()
                path.write_bytes(old + b'!')
                self.refuse()
                path.write_bytes(old)

    def test_shared_object_is_not_modified(self):
        link = self.root / 'other.o'
        link.hardlink_to(self.target)
        self.refuse()
        self.assertEqual(link.read_bytes(), self.old)


if __name__ == '__main__':
    unittest.main()
