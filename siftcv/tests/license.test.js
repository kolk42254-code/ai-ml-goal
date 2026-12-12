// Keys made by the Python tool must pass the browser check, and forged ones must fail.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const Lic = require('../js/license.js');

const TOOL = path.join(__dirname, '..', 'tools', 'license_tool.py');
const PY = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const subtle = globalThis.crypto && globalThis.crypto.subtle;
const hasPython = spawnSync(PY, ['--version']).status === 0;
const TODAY = new Date(2026, 11, 12);

function py(args) {
  const r = spawnSync(PY, [TOOL, ...args], { encoding: 'utf8' });
  if (r.status !== 0) throw new Error(r.stdout + r.stderr);
  return r.stdout.trim();
}

test('python keys pass the browser check', { skip: !hasPython || !subtle }, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'siftcv-'));
  const keyFile = path.join(dir, 'k.txt');
  const pub = py(['keygen', '--key', keyFile]).split('\n').pop().trim();
  const issue = (...a) => py(['issue', '--key', keyFile, '--no-log', '--quiet', ...a]);
  const pro = issue('--plan', 'pro', '--days', '31', '--to', 'Asha', '--start', '2026-12-01');
  const team = issue('--plan', 'team', '--days', '365', '--to', 'Sample College TPO', '--start', '2026-12-12');
  const old = issue('--plan', 'pro', '--days', '10', '--to', 'Old', '--start', '2026-01-01');

  let r = await Lic.check(pro, pub, { today: TODAY, subtle });
  assert.deepEqual([r.ok, r.plan, r.to, r.exp], [true, 'pro', 'Asha', '2027-01-01']);
  r = await Lic.check(team, pub, { today: TODAY, subtle });
  assert.equal(r.ok, true);
  assert.equal(r.plan, 'team');

  r = await Lic.check(old, pub, { today: TODAY, subtle });
  assert.equal(r.ok, false);
  assert.equal(r.expired, true);
  assert.match(r.reason, /ended on 2026-01-11/);

  // last valid day, then the day after
  assert.equal((await Lic.check(pro, pub, { today: new Date(2027, 0, 1), subtle })).ok, true);
  assert.equal((await Lic.check(pro, pub, { today: new Date(2027, 0, 2), subtle })).ok, false);

  // pasted with line breaks and spaces
  assert.equal((await Lic.check(' ' + pro.slice(0, 30) + '\n' + pro.slice(30) + ' ', pub, { today: TODAY, subtle })).ok, true);

  // forged payload with a real signature
  const [h, , sig] = pro.split('.');
  const forged = Buffer.from(JSON.stringify({ p: 'team', to: 'x', iat: '2026-12-12', exp: '2099-12-31', id: 'ffffffff' })).toString('base64url');
  assert.equal((await Lic.check([h, forged, sig].join('.'), pub, { today: TODAY, subtle })).ok, false);

  // one changed character in the signature
  const flip = pro.slice(0, -2) + (pro.slice(-2, -1) === 'A' ? 'B' : 'A') + pro.slice(-1);
  assert.equal((await Lic.check(flip, pub, { today: TODAY, subtle })).ok, false);

  // a key from someone else's key pair
  const otherPub = py(['keygen', '--key', path.join(dir, 'other.txt')]).split('\n').pop().trim();
  assert.equal((await Lic.check(pro, otherPub, { today: TODAY, subtle })).ok, false);

  // cancelled key
  const id = JSON.parse(Buffer.from(pro.split('.')[1], 'base64url').toString()).id;
  r = await Lic.check(pro, pub, { today: TODAY, subtle, revoked: [id] });
  assert.equal(r.ok, false);
  assert.match(r.reason, /cancelled/);

  fs.rmSync(dir, { recursive: true, force: true });
});

test('clear messages for wrong input', async () => {
  const pub = 'BGD-1LolWp0xyWHrdMY1bWjASbiSO2H6bOZpYi5g8p-2eQP-EAi4vJmkGunpVii8ZPLxsgwtfp9Rd6PClNRGIpk';   // RFC 6979 A.2.5 public key
  assert.match((await Lic.check('hello', pub, { subtle })).reason, /not a SiftCV license key/);
  assert.match((await Lic.check('SIFT1.abc', pub, { subtle })).reason, /not a SiftCV license key/);
  assert.match((await Lic.check('SIFT1.e30.AAAA', pub, { subtle })).reason, /incomplete/);
  assert.match((await Lic.check('SIFT1.e30.' + 'A'.repeat(86), '', { subtle })).reason, /not switched on/);
  assert.match((await Lic.check('SIFT1.e30.' + 'A'.repeat(86), pub, { subtle: null, today: TODAY })).reason, /https/);
});

test('local date is the calendar date, not UTC', () => {
  assert.equal(Lic.localDate(new Date(2027, 0, 1, 0, 30)), '2027-01-01');
  assert.equal(Lic.localDate(new Date(2026, 11, 31, 23, 59)), '2026-12-31');
});
