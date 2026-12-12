/* SiftCV license check.
   Keys are made offline with tools/license_tool.py and signed with ECDSA P-256 + SHA-256.
   This file holds only the public half (in config.js), so it can check keys but never make them.
   Key format: SIFT1.<base64url JSON payload>.<base64url 64-byte r||s signature> */
(function (root) {
  'use strict';

  var PREFIX = 'SIFT1';

  function b64uToBytes(s) {
    s = s.replace(/-/g, '+').replace(/_/g, '/');
    while (s.length % 4) s += '=';
    var bin = atob(s), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function utf8(bytes) {
    if (typeof TextDecoder !== 'undefined') return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    var s = '';
    for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
    return decodeURIComponent(escape(s));
  }
  function asciiBytes(s) {
    var out = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) out[i] = s.charCodeAt(i) & 255;
    return out;
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  // The user's own calendar date (not UTC), as YYYY-MM-DD.
  function localDate(d) {
    d = d || new Date();
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }

  function parse(key) {
    var k = String(key == null ? '' : key).replace(/\s+/g, '');
    var parts = k.split('.');
    if (parts.length !== 3 || parts[0] !== PREFIX || !/^[A-Za-z0-9_-]+$/.test(parts[1] + parts[2])) {
      return { error: 'This is not a SiftCV license key. It starts with SIFT1.' };
    }
    var payload, sig;
    try {
      payload = JSON.parse(utf8(b64uToBytes(parts[1])));
      sig = b64uToBytes(parts[2]);
    } catch (e) {
      return { error: 'The key is incomplete. Copy the whole key again.' };
    }
    if (sig.length !== 64 || !payload || typeof payload !== 'object') {
      return { error: 'The key is incomplete. Copy the whole key again.' };
    }
    return { key: k, signed: asciiBytes(parts[0] + '.' + parts[1]), sig: sig, payload: payload };
  }

  // Resolves to {ok: true, plan, to, exp, iat, id} or {ok: false, reason, expired?}.
  // opts: {today: Date, revoked: [ids], subtle: SubtleCrypto (tests)}
  function check(key, publicKey, opts) {
    opts = opts || {};
    var subtle = 'subtle' in opts ? opts.subtle : (root.crypto && root.crypto.subtle);
    var p = parse(key);
    if (p.error) return Promise.resolve({ ok: false, reason: p.error });
    if (!publicKey) return Promise.resolve({ ok: false, reason: 'Paid plans are not switched on in this copy of the app yet.' });
    if (!subtle) return Promise.resolve({ ok: false, reason: 'This browser cannot check keys on this page. Open the app from its https address.' });
    var pl = p.payload;
    var pub;
    try { pub = b64uToBytes(publicKey); } catch (e) { return Promise.resolve({ ok: false, reason: 'The app has a broken public key setting.' }); }
    return Promise.resolve()
      .then(function () { return subtle.importKey('raw', pub, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['verify']); })
      .then(function (k) { return subtle.verify({ name: 'ECDSA', hash: 'SHA-256' }, k, p.sig, p.signed); })
      .then(function (good) {
        if (!good) return { ok: false, reason: 'This key is not valid. Check that you copied all of it.' };
        if (pl.p !== 'pro' && pl.p !== 'team') return { ok: false, reason: 'This key is for a plan this app does not know.' };
        if ((opts.revoked || []).indexOf(pl.id) >= 0) return { ok: false, reason: 'This key was cancelled. Please contact support.' };
        var name = pl.p === 'team' ? 'Team' : 'Pro';
        if (typeof pl.exp !== 'string' || pl.exp < localDate(opts.today)) {
          return { ok: false, expired: true, plan: pl.p, exp: pl.exp, reason: 'This ' + name + ' key ended on ' + pl.exp + '. Renew to keep using ' + name + '.' };
        }
        return { ok: true, plan: pl.p, to: String(pl.to || ''), exp: pl.exp, iat: String(pl.iat || ''), id: String(pl.id || '') };
      }, function () {
        return { ok: false, reason: 'The key check failed in this browser. Try another browser.' };
      });
  }

  var api = { check: check, parse: parse, localDate: localDate, PREFIX: PREFIX };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.SiftLicense = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
