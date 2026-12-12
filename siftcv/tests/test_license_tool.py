"""Tests for tools/license_tool.py. Run: python -m unittest discover -s tests -p "test_*.py" """
import datetime
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, '..', 'tools', 'license_tool.py')
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
import license_tool as L  # noqa: E402

# RFC 6979 appendix A.2.5: P-256, SHA-256, message "sample"
RFC = dict(
    x=0xC9AFA9D845BA75166B5C215767B1D6934E50C3DB36E89B127B8A622B120F6721,
    ux=0x60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6,
    uy=0x7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299,
    k=0xA6E3C57DD01ABE90086538398355DD4C3B17AA873382B0F24D6129493D8AAD60,
    r=0xEFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716,
    s=0xF7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8,
)
TODAY = datetime.date(2026, 12, 12)


class Curve(unittest.TestCase):
    def test_self_test(self):
        L.self_test()

    def test_rfc6979_vector(self):
        self.assertEqual(L.public_from_private(RFC['x']), (RFC['ux'], RFC['uy']))
        sig = RFC['r'].to_bytes(32, 'big') + RFC['s'].to_bytes(32, 'big')
        self.assertEqual(L.sign(RFC['x'], b'sample', k=RFC['k']), sig)
        self.assertTrue(L.verify((RFC['ux'], RFC['uy']), b'sample', sig))
        self.assertFalse(L.verify((RFC['ux'], RFC['uy']), b'samplE', sig))

    def test_random_signatures(self):
        for i in range(5):
            d = L.secrets.randbelow(L.N - 1) + 1
            q = L.public_from_private(d)
            sig = L.sign(d, b'message %d' % i)
            self.assertTrue(L.verify(q, b'message %d' % i, sig))
            bad = bytes([sig[0] ^ 1]) + sig[1:]
            self.assertFalse(L.verify(q, b'message %d' % i, bad))

    def test_public_key_must_be_on_curve(self):
        good = L.public_bytes((RFC['ux'], RFC['uy']))
        self.assertEqual(L.public_from_bytes(good), (RFC['ux'], RFC['uy']))
        with self.assertRaises(ValueError):
            L.public_from_bytes(good[:-1] + bytes([good[-1] ^ 1]))

    def test_matches_cryptography_library(self):
        try:
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature
        except ImportError:
            self.skipTest('cryptography not installed')
        d = L.secrets.randbelow(L.N - 1) + 1
        q = L.public_from_private(d)
        sig = L.sign(d, b'cross check')
        pub = ec.EllipticCurvePublicNumbers(q[0], q[1], ec.SECP256R1()).public_key()
        r, s = int.from_bytes(sig[:32], 'big'), int.from_bytes(sig[32:], 'big')
        pub.verify(encode_dss_signature(r, s), b'cross check', ec.ECDSA(hashes.SHA256()))
        r2, s2 = decode_dss_signature(ec.derive_private_key(d, ec.SECP256R1()).sign(b'other way', ec.ECDSA(hashes.SHA256())))
        self.assertTrue(L.verify(q, b'other way', r2.to_bytes(32, 'big') + s2.to_bytes(32, 'big')))


class Licenses(unittest.TestCase):
    def setUp(self):
        self.d = L.secrets.randbelow(L.N - 1) + 1
        self.q = L.public_from_private(self.d)

    def test_issue_and_check(self):
        key, payload = L.make_license(self.d, 'pro', 31, 'Asha (asha@example.com)', TODAY)
        self.assertTrue(key.startswith('SIFT1.'))
        self.assertEqual(payload['exp'], '2027-01-12')
        ok, msg, pl = L.check_license(key, self.q, TODAY)
        self.assertTrue(ok, msg)
        self.assertEqual(pl['p'], 'pro')
        self.assertEqual(pl['to'], 'Asha (asha@example.com)')

    def test_non_ascii_customer_name(self):
        name = 'Priya ' + chr(0x092A) + chr(0x094D) + chr(0x0930)
        key, _ = L.make_license(self.d, 'team', 365, name, TODAY)
        ok, _, pl = L.check_license(key, self.q, TODAY)
        self.assertTrue(ok)
        self.assertEqual(pl['to'], name)

    def test_expiry(self):
        key, _ = L.make_license(self.d, 'pro', 10, 'x', datetime.date(2026, 1, 1))
        self.assertTrue(L.check_license(key, self.q, datetime.date(2026, 1, 11))[0])   # last day still valid
        ok, msg, _ = L.check_license(key, self.q, datetime.date(2026, 1, 12))
        self.assertFalse(ok)
        self.assertIn('expired', msg)

    def test_tampering_and_wrong_keys(self):
        key, _ = L.make_license(self.d, 'pro', 31, 'x', TODAY)
        head, body, sig = key.split('.')
        forged = L.b64u(b'{"p":"team","to":"x","iat":"2026-12-12","exp":"2099-01-01","id":"00000000"}')
        self.assertFalse(L.check_license(head + '.' + forged + '.' + sig, self.q, TODAY)[0])
        other = L.public_from_private(L.secrets.randbelow(L.N - 1) + 1)
        self.assertFalse(L.check_license(key, other, TODAY)[0])
        self.assertFalse(L.check_license('hello', self.q, TODAY)[0])
        self.assertFalse(L.check_license('SIFT1.!!!.???', self.q, TODAY)[0])
        # spaces and line breaks from copy-paste are ignored
        self.assertTrue(L.check_license(key[:20] + '\n ' + key[20:], self.q, TODAY)[0])

    def test_bad_plan_or_days(self):
        with self.assertRaises(ValueError):
            L.make_license(self.d, 'gold', 31, 'x', TODAY)
        with self.assertRaises(ValueError):
            L.make_license(self.d, 'pro', 0, 'x', TODAY)


class KeyFile(unittest.TestCase):
    def test_save_load_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'k.txt')
            q = L.save_private_key(path, 12345)
            self.assertEqual(L.load_private_key(path), (12345, q))
            with self.assertRaises(FileExistsError):
                L.save_private_key(path, 999)
            if os.name == 'posix':
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_mismatched_public_key_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'k.txt')
            L.save_private_key(path, 12345)
            text = open(path).read().replace('private=', 'private=1', 1)
            open(path, 'w').write(text)
            with self.assertRaises(ValueError):
                L.load_private_key(path)

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            key_file = os.path.join(tmp, 'k.txt')
            log = os.path.join(tmp, 'log.csv')
            out = subprocess.run([sys.executable, TOOL, 'keygen', '--key', key_file], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            public = out.stdout.strip().splitlines()[-1]
            again = subprocess.run([sys.executable, TOOL, 'keygen', '--key', key_file], capture_output=True, text=True)
            self.assertEqual(again.returncode, 1)          # refuses to replace the key
            out = subprocess.run([sys.executable, TOOL, 'issue', '--plan', 'team', '--days', '365', '--to', 'Sample College',
                                  '--key', key_file, '--log', log, '--quiet'], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            lic = out.stdout.strip()
            self.assertTrue(open(log).read().startswith('issued,id,plan,expires,customer'))
            out = subprocess.run([sys.executable, TOOL, 'verify', lic, '--public', public], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stdout)
            self.assertIn('VALID', out.stdout)


if __name__ == '__main__':
    unittest.main()
