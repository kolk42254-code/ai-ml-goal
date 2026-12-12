#!/usr/bin/env python3
"""SiftCV license key tool. Pure Python standard library: nothing to install,
works on a laptop or in Pydroid 3 on Android.

  keygen   Make your signing keys once. Keep the private key file secret.
  issue    Create a license key for a customer who paid.
  verify   Check a license key.

Examples
  python license_tool.py keygen
  python license_tool.py issue --plan pro --days 31 --to "Asha (asha@example.com)"
  python license_tool.py issue --plan team --days 365 --to "Sample College TPO"
  python license_tool.py verify SIFT1.xxxx.yyyy

Run it with no arguments (for example with Pydroid's play button) to get a menu.

How it works: a license key is a small JSON record signed with ECDSA on the
P-256 curve with SHA-256, the same algorithm browsers check with WebCrypto.
The web app holds only the PUBLIC key, so the website code cannot make keys.
Anyone holding the private key file can, so never upload or commit it.
By default the key file and the sales log go in a folder named siftcv-keys
in your home folder. Make a backup copy of that folder.
"""
import argparse
import base64
import datetime
import hashlib
import json
import os
import secrets
import sys

PREFIX = 'SIFT1'
PLANS = ('pro', 'team')
# Kept in your home folder, outside the website folder, so the secret key is never uploaded with the site.
KEY_DIR = os.path.join(os.path.expanduser('~'), 'siftcv-keys')
DEFAULT_KEY_FILE = os.path.join(KEY_DIR, 'license_private_key.txt')
LOG_FILE = os.path.join(KEY_DIR, 'licenses_issued.csv')

# NIST P-256 (secp256r1), FIPS 186-4 appendix D.1.2.3
P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
A = P - 3
B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
GX = 0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296
GY = 0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551

INF = (0, 1, 0)          # point at infinity in Jacobian coordinates
G = (GX, GY, 1)


def inv(x, m):
    """Modular inverse; m is prime (P and N both are)."""
    return pow(x % m, m - 2, m)


def on_curve(x, y):
    return 0 <= x < P and 0 <= y < P and (y * y - (x * x * x + A * x + B)) % P == 0


def jdouble(pt):
    # dbl-2001-b for a = -3 (Explicit-Formulas Database)
    x1, y1, z1 = pt
    if z1 == 0 or y1 == 0:
        return INF
    delta = z1 * z1 % P
    gamma = y1 * y1 % P
    beta = x1 * gamma % P
    alpha = 3 * (x1 - delta) * (x1 + delta) % P
    x3 = (alpha * alpha - 8 * beta) % P
    z3 = ((y1 + z1) ** 2 - gamma - delta) % P
    y3 = (alpha * (4 * beta - x3) - 8 * gamma * gamma) % P
    return (x3, y3, z3)


def jadd(p1, p2):
    # add-2007-bl (Explicit-Formulas Database)
    x1, y1, z1 = p1
    x2, y2, z2 = p2
    if z1 == 0:
        return p2
    if z2 == 0:
        return p1
    z1z1 = z1 * z1 % P
    z2z2 = z2 * z2 % P
    u1 = x1 * z2z2 % P
    u2 = x2 * z1z1 % P
    s1 = y1 * z2 * z2z2 % P
    s2 = y2 * z1 * z1z1 % P
    if u1 == u2:
        return jdouble(p1) if s1 == s2 else INF
    h = (u2 - u1) % P
    i = (2 * h) ** 2 % P
    j = h * i % P
    r = 2 * (s2 - s1) % P
    v = u1 * i % P
    x3 = (r * r - j - 2 * v) % P
    y3 = (r * (v - x3) - 2 * s1 * j) % P
    z3 = ((z1 + z2) ** 2 - z1z1 - z2z2) * h % P
    return (x3, y3, z3)


def mul(k, pt):
    # Plain double-and-add. Not constant-time, which is fine for a tool that
    # signs on your own device where nobody can time it.
    out = INF
    for bit in bin(k)[2:]:
        out = jdouble(out)
        if bit == '1':
            out = jadd(out, pt)
    return out


def affine(pt):
    x, y, z = pt
    if z == 0:
        return None
    zi = inv(z, P)
    zi2 = zi * zi % P
    return (x * zi2 % P, y * zi2 * zi % P)


def self_test():
    if not on_curve(GX, GY) or mul(N, G)[2] != 0:
        raise SystemExit('P-256 self-test failed: this Python build gives wrong results. Do not issue keys with it.')


# ------------------------------------------------------------------ ECDSA
def public_from_private(d):
    return affine(mul(d, G))


def public_bytes(q):
    return b'\x04' + q[0].to_bytes(32, 'big') + q[1].to_bytes(32, 'big')


def public_from_bytes(b):
    if len(b) != 65 or b[0] != 4:
        raise ValueError('public key must be 65 bytes (uncompressed point)')
    x, y = int.from_bytes(b[1:33], 'big'), int.from_bytes(b[33:], 'big')
    if not on_curve(x, y):
        raise ValueError('public key is not a point on P-256')
    return (x, y)


def sign(d, msg, k=None):
    """ECDSA P-256 + SHA-256. Returns the 64-byte r||s form WebCrypto expects.
    k is only for tests with published vectors; normally a fresh random k is used."""
    e = int.from_bytes(hashlib.sha256(msg).digest(), 'big')
    while True:
        kk = k if k is not None else secrets.randbelow(N - 1) + 1
        r = affine(mul(kk, G))[0] % N
        s = inv(kk, N) * (e + r * d) % N
        if r and s:
            return r.to_bytes(32, 'big') + s.to_bytes(32, 'big')
        if k is not None:
            raise ValueError('bad k')


def verify(q, msg, sig):
    if len(sig) != 64 or not on_curve(*q):
        return False
    r, s = int.from_bytes(sig[:32], 'big'), int.from_bytes(sig[32:], 'big')
    if not (1 <= r < N and 1 <= s < N):
        return False
    e = int.from_bytes(hashlib.sha256(msg).digest(), 'big')
    w = inv(s, N)
    pt = affine(jadd(mul(e * w % N, G), mul(r * w % N, (q[0], q[1], 1))))
    return pt is not None and pt[0] % N == r


# ------------------------------------------------------------------ license keys
def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode('ascii')


def unb64u(s):
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def make_license(d, plan, days, to, start=None):
    if plan not in PLANS:
        raise ValueError('plan must be one of: ' + ', '.join(PLANS))
    if days < 1 or days > 3660:
        raise ValueError('days must be between 1 and 3660')
    start = start or datetime.date.today()
    payload = {
        'p': plan,
        'to': to.strip()[:80],
        'iat': start.isoformat(),
        'exp': (start + datetime.timedelta(days=days)).isoformat(),
        'id': secrets.token_hex(4),
    }
    body = b64u(json.dumps(payload, separators=(',', ':')).encode('utf-8'))
    sig = sign(d, (PREFIX + '.' + body).encode('ascii'))
    return PREFIX + '.' + body + '.' + b64u(sig), payload


def check_license(key, q, today=None):
    """Returns (ok, message, payload)."""
    key = ''.join(str(key).split())
    parts = key.split('.')
    if len(parts) != 3 or parts[0] != PREFIX:
        return False, 'not a SiftCV license key', None
    try:
        payload = json.loads(unb64u(parts[1]).decode('utf-8'))
        sig = unb64u(parts[2])
    except (ValueError, UnicodeDecodeError):
        return False, 'damaged or incomplete key', None
    if not verify(q, (parts[0] + '.' + parts[1]).encode('ascii'), sig):
        return False, 'signature does not match (wrong key pair, or the key was changed)', payload
    today = (today or datetime.date.today()).isoformat()
    if str(payload.get('exp', '')) < today:
        return False, 'expired on ' + str(payload.get('exp')), payload
    return True, 'valid', payload


# ------------------------------------------------------------------ key file
def save_private_key(path, d, force=False):
    q = public_from_private(d)
    text = ('# SiftCV license PRIVATE key. Keep this file secret and backed up.\n'
            '# Anyone who has it can create paid licenses. Never upload, share or commit it.\n'
            'private=%064x\npublic=%s\n') % (d, b64u(public_bytes(q)))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if force else os.O_EXCL)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(text)
    return q


def load_private_key(path):
    vals = {}
    with open(path) as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                k, v = line.strip().split('=', 1)
                vals[k] = v
    d = int(vals['private'], 16)
    if not 1 <= d < N:
        raise ValueError('private key out of range')
    q = public_from_private(d)
    if 'public' in vals and vals['public'] != b64u(public_bytes(q)):
        raise ValueError('the public key in the file does not match the private key')
    return d, q


def log_issue(payload, path=LOG_FILE):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, 'a') as f:
        if new:
            f.write('issued,id,plan,expires,customer\n')
        to = '"' + payload['to'].replace('"', '""') + '"'
        f.write('%s,%s,%s,%s,%s\n' % (payload['iat'], payload['id'], payload['p'], payload['exp'], to))


# ------------------------------------------------------------------ commands
def cmd_keygen(args):
    if os.path.exists(args.key) and not args.force:
        print('A key file already exists at %s.' % args.key)
        print('Making a new one would cancel every license you have issued. Use --force only if you mean it.')
        return 1
    d = secrets.randbelow(N - 1) + 1
    q = save_private_key(args.key, d, force=args.force)
    print('Private key saved to: %s  (keep it secret and make a backup copy)' % os.path.abspath(args.key))
    print('')
    print('Public key. Paste it into js/config.js as licensePublicKey:')
    print(b64u(public_bytes(q)))
    return 0


def cmd_issue(args):
    d, q = load_private_key(args.key)
    start = datetime.date.fromisoformat(args.start) if args.start else None
    key, payload = make_license(d, args.plan, args.days, args.to, start)
    ok, msg, _ = check_license(key, q, start)
    if not ok:
        print('Internal check failed: ' + msg)
        return 1
    if not args.no_log:
        log_issue(payload, args.log)
    if args.quiet:
        print(key)
        return 0
    plan = 'Team' if payload['p'] == 'team' else 'Pro'
    print('License key for %s (%s, valid till %s):' % (payload['to'] or 'customer', plan, payload['exp']))
    print(key)
    print('')
    print('Message you can send:')
    print('Thank you for buying SiftCV %s! Open the app, tap "Have a key?" on the Pricing page and paste this key: %s' % (plan, key))
    return 0


def cmd_verify(args):
    if args.public:
        q = public_from_bytes(unb64u(args.public))
    else:
        q = load_private_key(args.key)[1]
    ok, msg, payload = check_license(args.license, q)
    print(('VALID: ' if ok else 'NOT VALID: ') + msg)
    if payload:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0 if ok else 1


def menu():
    print('SiftCV license tool')
    print('  1  Make keys (first time only)')
    print('  2  Issue a license key')
    print('  3  Check a license key')
    choice = input('Choose 1, 2 or 3: ').strip()
    ns = argparse.Namespace(key=DEFAULT_KEY_FILE, force=False, log=LOG_FILE, no_log=False, quiet=False, start=None, public=None)
    if choice == '1':
        return cmd_keygen(ns)
    if choice == '2':
        ns.plan = input('Plan (pro or team): ').strip().lower()
        ns.days = int(input('Days valid (31 for a month, 365 for a year): ').strip() or '31')
        ns.to = input('Customer name or email: ').strip()
        return cmd_issue(ns)
    if choice == '3':
        ns.license = input('Paste the key: ').strip()
        return cmd_verify(ns)
    print('Nothing done.')
    return 1


def main(argv=None):
    self_test()
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        return menu()
    ap = argparse.ArgumentParser(description='SiftCV license key tool')
    sub = ap.add_subparsers(dest='cmd', required=True)
    k = sub.add_parser('keygen', help='make the signing key pair (once)')
    k.add_argument('--key', default=DEFAULT_KEY_FILE)
    k.add_argument('--force', action='store_true', help='overwrite an existing key file')
    i = sub.add_parser('issue', help='create a license key')
    i.add_argument('--plan', choices=PLANS, required=True)
    i.add_argument('--days', type=int, default=31)
    i.add_argument('--to', default='', help='customer name or email, shown in the app')
    i.add_argument('--start', help='start date YYYY-MM-DD (default today)')
    i.add_argument('--key', default=DEFAULT_KEY_FILE)
    i.add_argument('--log', default=LOG_FILE)
    i.add_argument('--no-log', action='store_true')
    i.add_argument('--quiet', action='store_true', help='print only the key')
    v = sub.add_parser('verify', help='check a license key')
    v.add_argument('license')
    v.add_argument('--key', default=DEFAULT_KEY_FILE)
    v.add_argument('--public', help='check with this public key instead of the key file')
    args = ap.parse_args(argv)
    return {'keygen': cmd_keygen, 'issue': cmd_issue, 'verify': cmd_verify}[args.cmd](args)


if __name__ == '__main__':
    sys.exit(main())
