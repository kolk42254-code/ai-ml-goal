/* Browser tests for the SiftCV page (Playwright + Chromium).
   Setup once:  npm i -D playwright && npx playwright install chromium
   Run:         npm run test:ui      (set SIFT_SHOTS=some/folder to also save screenshots) */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const zlib = require('node:zlib');
const { execFileSync } = require('node:child_process');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..', '..');
const FIX = path.join(ROOT, 'tests', 'fixtures');
const SHOTS = process.env.SIFT_SHOTS || '';
const PY = process.env.PYTHON || 'python3';
const TYPES = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml', '.png': 'image/png', '.woff2': 'font/woff2', '.webmanifest': 'application/manifest+json',
  '.txt': 'text/plain; charset=utf-8'
};
const fixture = (n) => fs.readFileSync(path.join(FIX, n), 'utf8');

function serve() {
  const server = http.createServer((req, res) => {
    let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    if (p.endsWith('/')) p += 'index.html';
    const file = path.join(ROOT, path.normalize(p));
    if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); res.end('not found'); return; }
    res.writeHead(200, { 'content-type': TYPES[path.extname(file)] || 'application/octet-stream' });
    fs.createReadStream(file).pipe(res);
  });
  return new Promise((ok) => server.listen(0, '127.0.0.1', () => ok(server)));
}

// ---------------------------------------------------------------- test files
function crc32(buf) {
  let crc = 0xFFFFFFFF;
  for (const b of buf) { let c = (crc ^ b) & 0xFF; for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xEDB88320 : c >>> 1; crc = (crc >>> 8) ^ c; }
  return (crc ^ 0xFFFFFFFF) >>> 0;
}
function zip(files) {
  const parts = [], central = [];
  let offset = 0;
  for (const [name, text] of Object.entries(files)) {
    const data = Buffer.from(text, 'utf8'), comp = zlib.deflateRawSync(data), nb = Buffer.from(name), crc = crc32(data);
    const h = Buffer.alloc(30);
    h.writeUInt32LE(0x04034b50, 0); h.writeUInt16LE(20, 4); h.writeUInt16LE(8, 8); h.writeUInt32LE(crc, 14);
    h.writeUInt32LE(comp.length, 18); h.writeUInt32LE(data.length, 22); h.writeUInt16LE(nb.length, 26);
    const c = Buffer.alloc(46);
    c.writeUInt32LE(0x02014b50, 0); c.writeUInt16LE(20, 4); c.writeUInt16LE(20, 6); c.writeUInt16LE(8, 10); c.writeUInt32LE(crc, 16);
    c.writeUInt32LE(comp.length, 20); c.writeUInt32LE(data.length, 24); c.writeUInt16LE(nb.length, 28); c.writeUInt32LE(offset, 42);
    parts.push(h, nb, comp); central.push(c, nb);
    offset += 30 + nb.length + comp.length;
  }
  const cd = Buffer.concat(central), end = Buffer.alloc(22), n = Object.keys(files).length;
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(n, 8); end.writeUInt16LE(n, 10); end.writeUInt32LE(cd.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...parts, cd, end]);
}
function makeDocx() {
  const NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"';
  const p = (t, bullet) => '<w:p>' + (bullet ? '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr><w:tabs><w:tab w:val="left" w:pos="720"/></w:tabs></w:pPr>' : '') +
    '<w:r><w:t xml:space="preserve">' + t + '</w:t></w:r></w:p>';
  const box = '<w:p><w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wps:txbx><w:txbxContent>' + p('Tools: Docker and Kubernetes') +
    '</w:txbxContent></wps:txbx></w:drawing></mc:Choice><mc:Fallback><w:pict><v:textbox><w:txbxContent>' + p('Tools: Docker and Kubernetes') +
    '</w:txbxContent></v:textbox></w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>';
  const body = [p('Meera Iyer'), p('Java Developer'), p('Skills'), p('Java, Spring Boot, Hibernate, MySQL, REST APIs, Git, JUnit'),
    p('Experience'), p('Software Engineer | Sample Tech | Jun 2022 - Present'),
    p('Built 12 REST APIs with Spring Boot for the payments team', true),
    p('Cut the response time of the order service by 35% with MySQL indexes', true),
    p('Wrote 300 JUnit tests and raised code coverage from 40% to 78%', true),
    p('Worked with the R&amp;D group on a fraud alert prototype', true), box,
    p('Education'), p('B.Tech Computer Science | Sample Institute | 2018 - 2022')].join('');
  return zip({
    '[Content_Types].xml': '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>',
    'word/header1.xml': '<?xml version="1.0"?><w:hdr ' + NS + '>' + p('meera.sample@example.com | +91 55555 07777') + '</w:hdr>',
    'word/document.xml': '<?xml version="1.0"?><w:document ' + NS + '><w:body>' + body + '</w:body></w:document>'
  });
}
function makeKeys() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'siftcv-ui-'));
  const key = path.join(dir, 'k.txt'), tool = path.join(ROOT, 'tools', 'license_tool.py');
  execFileSync(PY, [tool, 'keygen', '--key', key], { encoding: 'utf8' });
  const pub = /public=(\S+)/.exec(fs.readFileSync(key, 'utf8'))[1];
  const issue = (...a) => execFileSync(PY, [tool, 'issue', '--key', key, '--no-log', '--quiet', ...a], { encoding: 'utf8' }).trim();
  const out = { pub, team: issue('--plan', 'team', '--days', '30', '--to', 'Test College'), pro: issue('--plan', 'pro', '--days', '30'),
    expired: issue('--plan', 'pro', '--days', '30', '--start', '2020-01-01') };
  fs.rmSync(dir, { recursive: true, force: true });
  return out;
}

// ---------------------------------------------------------------- browser helpers
let browser, server, base, keys, files;
test.before(async () => {
  server = await serve();
  base = 'http://127.0.0.1:' + server.address().port + '/';
  browser = await chromium.launch();
  keys = makeKeys();
  const ctx = await browser.newContext();
  const pg = await ctx.newPage();
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
  await pg.setContent('<pre style="font:11pt/1.4 Arial,sans-serif;white-space:pre-wrap">' + esc(fixture('resume_java_strong.txt')) + '</pre>');
  files = {
    pdf: { name: 'rohan-mehta.pdf', mimeType: 'application/pdf', buffer: await pg.pdf({ format: 'A4' }) },
    docx: { name: 'meera-iyer.docx', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', buffer: makeDocx() },
    txt: { name: 'rahul-kumar.txt', mimeType: 'text/plain', buffer: Buffer.from(fixture('resume_fresher_cs.txt')) },
    doc: { name: 'old-resume.doc', mimeType: 'application/msword', buffer: Buffer.from('not really a word file') }
  };
  await ctx.close();
});
test.after(async () => { await browser.close(); server.close(); });

async function open(opts = {}) {
  const ctx = await browser.newContext({
    viewport: opts.viewport || { width: 1280, height: 900 }, deviceScaleFactor: 1, colorScheme: opts.colorScheme || 'light',
    serviceWorkers: opts.sw ? 'allow' : 'block', permissions: ['clipboard-read', 'clipboard-write']
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push('pageerror: ' + e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
  if (opts.publicKey) {
    const cfg = fs.readFileSync(path.join(ROOT, 'js', 'config.js'), 'utf8') + '\nwindow.SIFT_CONFIG.licensePublicKey = ' + JSON.stringify(opts.publicKey) + ';\n';
    await page.route('**/js/config.js', (r) => r.fulfill({ status: 200, contentType: 'text/javascript', body: cfg }));
  }
  await page.goto((opts.base || base) + (opts.hash || ''));
  await page.waitForSelector('#report .score, #report p', { state: 'attached' });
  return { ctx, page, errors };
}
const text = (page, sel) => page.locator(sel).first().innerText();
const scoreOf = async (page, sel) => parseInt(await text(page, sel), 10);
async function shot(page, name) { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, name + '.png'), fullPage: true }); }

// ---------------------------------------------------------------- tests
test('first visit shows the example report and free-plan limits', async () => {
  const { ctx, page, errors } = await open();
  const score = await scoreOf(page, '#report .score');
  assert.ok(score >= 0 && score <= 100, 'score ' + score);
  assert.match(await text(page, '#report .grade'), /^(Strong|Good|Fair|Low match)/);
  assert.match(await text(page, '#report .example'), /made-up/);
  assert.ok(await page.locator('#report ol.fixes li').count() >= 3);
  assert.ok(await page.locator('#report .chip.miss').count() >= 1);
  assert.equal(await page.locator('#report .rw').count(), 2, 'free plan shows 2 rewrites');
  assert.match(await text(page, '#report .lock'), /Pro shows all/);
  assert.equal(await page.locator('[data-act=print]').count(), 0, 'no print on free');
  assert.equal(await text(page, '#usage'), '5 of 5 free checks left today. The example is always free.');
  assert.equal(await text(page, '#plan-badge'), 'Free plan');
  await shot(page, 'desktop-check');
  // Copy report puts plain text on the clipboard.
  await page.click('[data-act=copy-report]');
  assert.match(await page.evaluate(() => navigator.clipboard.readText()), /^SiftCV match report/);
  // Without a public key in config, keys cannot be switched on.
  await page.goto(base + '#pricing');
  await page.fill('#key-input', keys.pro);
  await page.click('#key-form button[type=submit]');
  await page.waitForSelector('#key-msg:not([hidden])');
  assert.match(await text(page, '#key-msg'), /not switched on/);
  assert.match(await text(page, '#plans'), /Paid plans open soon/);
  await shot(page, 'desktop-pricing');
  await page.goto(base + '#policies');
  assert.match(await text(page, '#policy'), /not uploaded/);
  assert.match(await text(page, '#policy'), /within 7 days/);
  assert.deepEqual(errors, []);
  await ctx.close();
});

test('free plan counts 5 different checks a day; repeats and the example are free', async () => {
  const { ctx, page, errors } = await open();
  const jd = await page.evaluate(() => SiftEngine.SAMPLE_JD);
  await page.fill('#resume', fixture('resume_data_strong.txt'));
  await page.fill('#jd', jd);
  await page.click('#check-btn');
  assert.match(await text(page, '#usage'), /^4 of 5/);
  const strong = await scoreOf(page, '#report .score');
  assert.ok(strong >= 80, 'strong resume scored ' + strong);
  assert.equal(await page.locator('#report .example').count(), 0);
  await page.click('#check-btn');
  assert.match(await text(page, '#usage'), /^4 of 5/, 'same input again is free');
  for (let i = 1; i <= 4; i++) { await page.fill('#jd', jd + '\nNote ' + i); await page.click('#check-btn'); }
  assert.match(await text(page, '#usage'), /^0 of 5/);
  await page.fill('#jd', jd + '\nNote 5');
  await page.click('#check-btn');
  assert.match(await text(page, '#check-msg'), /used today's 5 free checks/);
  await page.click('#example-btn');
  assert.match(await text(page, '#report .example'), /made-up/);
  await page.fill('#resume', 'too short');
  await page.fill('#jd', jd);
  await page.reload();
  assert.match(await text(page, '#usage'), /^0 of 5/, 'count survives a reload');
  assert.equal(await page.inputValue('#resume'), 'too short', 'draft survives a reload');
  assert.deepEqual(errors, []);
  await ctx.close();
});

test('reads PDF and Word resumes in the browser', async () => {
  const { ctx, page, errors } = await open();
  await page.setInputFiles('#resume-file', files.pdf);
  await page.waitForFunction(() => /rohan-mehta\.pdf, \d+ words/.test(document.querySelector('#resume-meta').textContent));
  const fromPdf = await page.inputValue('#resume');
  assert.match(fromPdf, /Rohan Mehta/);
  assert.match(fromPdf, /Spring Boot/);
  await page.fill('#jd', fixture('jd_java_backend.txt'));
  await page.click('#check-btn');
  const pdfScore = await scoreOf(page, '#report .score');
  const txtScore = await page.evaluate((a) => SiftEngine.analyze(a[0], a[1]).score, [fixture('resume_java_strong.txt'), fixture('jd_java_backend.txt')]);
  console.log('  java resume: PDF upload scored ' + pdfScore + ', plain text scored ' + txtScore);
  assert.ok(Math.abs(pdfScore - txtScore) <= 5, 'PDF text should score like the plain text');

  await page.setInputFiles('#resume-file', files.docx);
  await page.waitForFunction(() => /meera-iyer\.docx, \d+ words/.test(document.querySelector('#resume-meta').textContent));
  const fromDocx = await page.inputValue('#resume');
  assert.match(fromDocx, /meera\.sample@example\.com/, 'header text is read');
  assert.match(fromDocx, /\u2022 Built 12 REST APIs/, 'list paragraphs keep a bullet');
  assert.match(fromDocx, /R&D group/, 'XML entities decoded');
  assert.equal(fromDocx.split('Tools: Docker and Kubernetes').length - 1, 1, 'text box read once');
  assert.doesNotMatch(fromDocx, /\t/);

  await page.setInputFiles('#resume-file', files.doc);
  await page.waitForSelector('#check-msg:not([hidden])');
  assert.match(await text(page, '#check-msg'), /old Word \.doc file/);
  assert.deepEqual(errors, []);
  await ctx.close();
});

test('ranks resumes; the free plan uses the first 3 files', async () => {
  const { ctx, page, errors } = await open({ hash: '#rank' });
  await page.waitForSelector('#rank-out table');
  assert.equal(await page.locator('#rank-out tbody tr').count(), 3, 'example batch');
  assert.match(await text(page, '#rank-out .example'), /made-up/);
  assert.equal(await text(page, '#rank-limit'), 'Up to 3 at a time on your plan');
  await page.fill('#rank-jd', fixture('jd_java_backend.txt'));
  await page.setInputFiles('#rank-file', [files.pdf, files.docx, files.doc, files.txt]);
  assert.match(await text(page, '#rank-list'), /4 files chosen/);
  await page.click('#rank-btn');
  await page.waitForFunction(() => /^Ranked/.test(document.querySelector('#rank-note').textContent));
  assert.equal(await text(page, '#rank-note'), 'Ranked 2 resumes; 1 could not be used. Used the first 3 of 4 files. Team ranks up to 500 at a time.');
  const rows = page.locator('#rank-out tbody tr');
  assert.equal(await rows.count(), 3);
  assert.match(await rows.nth(0).innerText(), /Rohan Mehta/);
  assert.match(await rows.nth(1).innerText(), /Meera Iyer/);
  assert.match(await rows.nth(2).innerText(), /old Word \.doc/);
  assert.match(await text(page, '#rank-out .lock'), /Spreadsheet export/);
  assert.equal(await page.locator('[data-act=copy-csv]').count(), 0);
  await page.locator('#rank-out [data-cand]').first().click();
  await page.waitForSelector('#cand .score');
  assert.match(await text(page, '#cand h2'), /Rohan Mehta/);
  await shot(page, 'desktop-rank');
  assert.deepEqual(errors, []);
  await ctx.close();
});

test('license keys switch plans on and off', async () => {
  const { ctx, page, errors } = await open({ hash: '#pricing', publicKey: keys.pub });
  const tryKey = async (k) => {
    await page.fill('#key-input', k);
    await page.click('#key-form button[type=submit]');
    await page.waitForSelector('#key-msg:not([hidden])');
    const t = await text(page, '#key-msg');
    await page.evaluate(() => { document.querySelector('#key-msg').hidden = true; });
    return t;
  };
  const parts = keys.pro.split('.');
  const payload = JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'));
  payload.p = 'team';
  const forged = parts[0] + '.' + Buffer.from(JSON.stringify(payload)).toString('base64url') + '.' + parts[2];
  assert.match(await tryKey(forged), /not valid/);
  assert.match(await tryKey('hello'), /not a SiftCV license key/);
  assert.match(await tryKey(keys.expired), /ended on 2020-01-31/);
  assert.equal(await text(page, '#plan-badge'), 'Free plan');
  assert.match(await tryKey(keys.team), /^Team is on until/);
  assert.equal(await text(page, '#plan-badge'), 'Team plan');
  assert.match(await text(page, '#key-status'), /licensed to Test College/);

  await page.goto(base + '#rank');
  assert.equal(await text(page, '#rank-limit'), 'Up to 500 at a time on your plan');
  await page.fill('#rank-jd', fixture('jd_java_backend.txt'));
  await page.setInputFiles('#rank-file', [files.pdf, files.docx, files.doc, files.txt]);
  await page.click('#rank-btn');
  await page.waitForFunction(() => /^Ranked/.test(document.querySelector('#rank-note').textContent));
  assert.equal(await text(page, '#rank-note'), 'Ranked 3 resumes; 1 could not be used.');
  await page.click('[data-act=copy-csv]');
  const csv = await page.evaluate(() => navigator.clipboard.readText());
  assert.match(csv, /^Rank,Candidate,File,Score/);
  assert.equal(csv.split('\r\n').length, 5);
  assert.equal(await page.locator('[data-act=download-csv]').count(), 1);

  await page.goto(base + '#check');
  assert.equal(await text(page, '#usage'), 'Team: unlimited checks.');
  await page.click('#example-btn');
  assert.equal(await page.locator('#report .lock').count(), 0, 'all rewrites on paid plans');
  assert.equal(await page.locator('[data-act=print]').count(), 1);

  await page.reload();
  await page.waitForFunction(() => document.querySelector('#plan-badge').textContent === 'Team plan');
  await page.goto(base + '#pricing');
  await page.click('#key-remove');
  assert.equal(await text(page, '#plan-badge'), 'Free plan');
  assert.match(await tryKey(keys.pro), /^Pro is on until/);
  assert.equal(await text(page, '#plan-badge'), 'Pro plan');
  assert.deepEqual(errors, []);
  await ctx.close();
});

test('fits phone and tablet widths without sideways overflow', async () => {
  for (const width of [360, 400, 700]) {
    const { ctx, page, errors } = await open({ viewport: { width, height: 800 } });
    for (const hash of ['#check', '#rank', '#pricing', '#policies']) {
      await page.goto(base + hash);
      if (hash === '#rank') await page.waitForSelector('#rank-out table');
      const r = await page.evaluate(() => {
        const W = document.documentElement.clientWidth, bad = [];
        for (const el of document.querySelectorAll('body *')) {
          if (el.closest('.sr') || el.closest('[hidden]')) continue;
          const b = el.getBoundingClientRect();
          if (b.width && b.height && (b.right > W + 1 || b.left < -1)) bad.push((el.id ? '#' + el.id : el.tagName + '.' + el.className) + ' ' + Math.round(b.left) + '..' + Math.round(b.right));
        }
        for (const s of document.querySelectorAll('.scroll')) if (s.scrollWidth > s.clientWidth + 1 && W <= 600) bad.push('scrolling table ' + s.scrollWidth + '>' + s.clientWidth);
        return { W, bad: bad.slice(0, 8) };
      });
      assert.deepEqual(r.bad, [], width + 'px ' + hash);
      if (width === 360 && (hash === '#check' || hash === '#rank')) await shot(page, 'phone-' + hash.slice(1));
    }
    const small = await page.evaluate(() => {
      const out = [];
      for (const el of document.querySelectorAll('#view-policies *, .foot *')) {
        const fs = parseFloat(getComputedStyle(el).fontSize);
        if (el.textContent.trim() && fs < 13) out.push(el.tagName + ' ' + fs);
      }
      return out;
    });
    assert.deepEqual(small, []);
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

test('dark mode follows the device and the viewer theme', async () => {
  const { ctx, page, errors } = await open({ colorScheme: 'dark' });
  assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor), 'rgb(7, 15, 38)');
  await shot(page, 'desktop-check-dark');
  await page.evaluate(() => { document.documentElement.dataset.theme = 'light'; });
  assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor), 'rgb(255, 255, 255)');
  assert.deepEqual(errors, []);
  await ctx.close();
});

test('works offline after the first visit', async () => {
  const own = await serve();
  const ownBase = 'http://127.0.0.1:' + own.address().port + '/';
  const { ctx, page, errors } = await open({ sw: true, base: ownBase });
  await page.waitForFunction(() => navigator.serviceWorker && navigator.serviceWorker.controller, null, { timeout: 15000 });
  own.close();
  own.closeAllConnections();
  await page.reload();
  await page.waitForSelector('#report .score');
  assert.match(await text(page, '#report .example'), /made-up/);
  assert.deepEqual(errors.filter((e) => !/ERR_CONNECTION_REFUSED|Failed to load resource/.test(e)), []);
  await ctx.close();
});
