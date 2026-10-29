"""Offline safety/measurement regression, no hardware or privilege required."""
import importlib.util
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('scp_check', HERE / 'vendor-scp-check.py')
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class ScpCheckTests(unittest.TestCase):
    def test_unknown_firmware_is_incomplete(self):
        with self.assertRaises(check.IncompleteError):
            check.tick_address(bytes(121104))

    def test_audited_production_tick_when_cache_present(self):
        payload = HERE.parent.parent / 'fw-out/vendor-scp.bin'
        if not payload.exists():
            self.skipTest('optional production artifact cache absent')
        self.assertEqual(check.tick_address(payload.read_bytes()), 0x4002C7C0)

    def package(self):
        data = bytearray(4096)
        struct.pack_into('<I', data, 0x10, 0x89119800)
        struct.pack_into('<II', data, 0x20, 1, len(data))
        data[64:67] = b'scp'
        struct.pack_into('<II', data, 64 + 64, 512, 4)
        data[512:516] = b'test'
        struct.pack_into('<I', data, 0x14,
                         (sum(struct.unpack('<1024I', data)) + 0x5F0A6C39) & 0xFFFFFFFF)
        return data

    def parse(self, data):
        with tempfile.TemporaryFile() as f:
            f.seek(check.PKG_OFFSET)
            f.write(data)
            f.flush()
            return check.parse_package(f.fileno())

    def test_package_and_payload(self):
        metadata, payload = self.parse(self.package())
        self.assertTrue(metadata['checksum_ok'])
        self.assertEqual(payload, b'test')

    def test_bad_checksum_is_failure(self):
        data = self.package()
        data[512] ^= 1
        with self.assertRaisesRegex(ValueError, 'checksum'):
            self.parse(data)

    def test_unbounded_header_is_rejected_before_read(self):
        data = self.package()
        struct.pack_into('<I', data, 0x24, 0xFFFFFFFF)
        with self.assertRaisesRegex(ValueError, 'bounds'):
            self.parse(data)

    def samples(self, start, end):
        return [dict(before_raw_ns=0, after_raw_ns=1000, tick=start),
                dict(before_raw_ns=10_000_000_000, after_raw_ns=10_000_001_000, tick=end)]

    def test_100hz_and_32bit_rollover(self):
        for start, end in [(2000, 3000), (0xFFFFFFF0, 984)]:
            self.assertTrue(check.measure(self.samples(start, end), 'tick', 32, 100, 2)['passed'])

    def test_stuck_and_wrong_rate_are_failures(self):
        for end in (2000, 2500, 3400):
            self.assertFalse(check.measure(self.samples(2000, end), 'tick', 32, 100, 2)['passed'])

    def test_legacy_defaults_refuse_before_hardware_access(self):
        env = dict(os.environ)
        for name in ('E902_LEGACY_UNSAFE_ACK', 'E902_APPLY_LEGACY_CARD_CHANGES',
                     'E902_CHANGE_GLOBAL_FTRACE'):
            env.pop(name, None)
        for name in ('mbping.py', 'mbw.py', 'rate.py', 'e902-noble-check.sh', 'hw-sweep.sh'):
            with self.subTest(name=name):
                cmd = ['python3' if name.endswith('.py') else 'sh', str(HERE / name)]
                result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=5)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('REFUSED', result.stderr)
                self.assertNotIn('/dev/mem', result.stderr)

    def test_production_plan_excludes_experimental_patch(self):
        builder = HERE.parent.parent / 'vendor-scp/build.sh'
        result = subprocess.run(['bash', str(builder), '--plan'],
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 5)
        self.assertNotIn('0005', result.stdout)

    def test_builder_clean_refuses_before_toolchain_or_git(self):
        builder = HERE.parent.parent / 'vendor-scp/build.sh'
        result = subprocess.run(['bash', str(builder), '--clean'],
                                capture_output=True, text=True, timeout=5,
                                env={**os.environ, 'TC': '/nonexistent-toolchain'})
        self.assertEqual(result.returncode, 2)
        self.assertIn('REFUSED', result.stderr)
        self.assertNotIn('toolchain', result.stderr)


if __name__ == '__main__':
    unittest.main()
