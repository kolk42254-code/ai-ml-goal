/* SiftCV app: views, file reading, report rendering, plans and license keys. */
(function () {
  'use strict';

  const C = Object.assign({
    brand: 'SiftCV', siteUrl: '', businessName: '', businessAddress: '', supportEmail: '', whatsappNumber: '',
    paymentLinks: {}, upiId: '', upiName: '', prices: { pro: 99, team: 1999 }, refundDays: 7,
    freeChecksPerDay: 5, freeBatchLimit: 3, teamBatchLimit: 500, licensePublicKey: '', revokedLicenseIds: []
  }, window.SIFT_CONFIG || {});
  const E = window.SiftEngine, Lic = window.SiftLicense, F = window.SiftFiles;
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.prototype.slice.call(document.querySelectorAll(s));
  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ESC[c]);
  const money = (n) => Number(n).toLocaleString('en-IN');
  const framed = (() => { try { return window.self !== window.top; } catch (e) { return true; } })();
  const store = {
    get(k, d) { try { const v = localStorage.getItem('siftcv.' + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem('siftcv.' + k, JSON.stringify(v)); } catch (e) { /* private mode */ } },
    del(k) { try { localStorage.removeItem('siftcv.' + k); } catch (e) { /* ignore */ } }
  };
  const draft = {
    get() { try { return JSON.parse(sessionStorage.getItem('siftcv.draft') || 'null'); } catch (e) { return null; } },
    set(v) { try { sessionStorage.setItem('siftcv.draft', JSON.stringify(v)); } catch (e) { /* ignore */ } }
  };
  const words = (t) => (String(t).match(/[A-Za-z0-9][A-Za-z0-9'+#.&/-]*/g) || []).length;   // same count as the engine
  function hash(s) { let h = 5381; for (let i = 0; i < s.length; i++) h = (h * 33 + s.charCodeAt(i)) | 0; return String(h); }
  const shareUrl = C.siteUrl || (framed || location.protocol === 'file:' ? '' : location.href.split('#')[0]);

  const els = {
    resume: $('#resume'), jd: $('#jd'), report: $('#report'), usage: $('#usage'), checkMsg: $('#check-msg'),
    resumeMeta: $('#resume-meta'), jdMeta: $('#jd-meta'), resumeFile: $('#resume-file'),
    rankJd: $('#rank-jd'), rankFile: $('#rank-file'), rankList: $('#rank-list'), rankOut: $('#rank-out'),
    rankNote: $('#rank-note'), rankMsg: $('#rank-msg'), rankProgress: $('#rank-progress'), rankLimit: $('#rank-limit'),
    badge: $('#plan-badge'), plans: $('#plans'), keyInput: $('#key-input'), keyMsg: $('#key-msg'),
    keyStatus: $('#key-status'), keyRemove: $('#key-remove'), policy: $('#policy')
  };

  let plan = 'free';
  let license = null;          // result of a successful key check
  let expiredNote = '';
  let view = 'check';
  let lastReport = null;
  let rankFiles = [];
  let rankResult = null;
  let rankIsExample = false;

  const ICON = {
    pass: '<svg class="ico-pass" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11" style="fill:currentColor"/><path d="M7 12.5l3.2 3.2L17 9" style="fill:none;stroke:var(--bg);stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round"/></svg>',
    warn: '<svg class="ico-warn" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10" style="fill:none;stroke:currentColor;stroke-width:2.2"/><path d="M12 6.5v7" style="stroke:currentColor;stroke-width:2.4;stroke-linecap:round"/><circle cx="12" cy="17.2" r="1.5" style="fill:currentColor"/></svg>',
    fail: '<svg class="ico-fail" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11" style="fill:currentColor"/><path d="M8 8l8 8M16 8l-8 8" style="stroke:var(--bg);stroke-width:2.4;stroke-linecap:round"/></svg>'
  };
  const STATUS_WORD = { pass: 'Good', warn: 'Could be better', fail: 'Fix this' };

  // ------------------------------------------------------------------ plan and usage
  const planName = (p) => (p === 'team' ? 'Team' : p === 'pro' ? 'Pro' : 'Free');
  const isPaid = () => plan !== 'free';
  function usageToday() {
    const u = store.get('usage', null), d = Lic.localDate();
    return u && u.d === d ? u : { d: d, n: 0 };
  }
  const checksLeft = () => Math.max(0, C.freeChecksPerDay - usageToday().n);
  function countCheck(key) {
    const u = usageToday();
    if (u.last === key) return;            // the same check again is free
    u.n += 1; u.last = key;
    store.set('usage', u);
  }
  function updatePlanUi() {
    els.badge.textContent = planName(plan) + ' plan';
    els.badge.classList.toggle('paid', isPaid());
    if (isPaid()) els.usage.textContent = planName(plan) + ': unlimited checks.';
    else {
      const left = checksLeft();
      els.usage.textContent = expiredNote || (left + ' of ' + C.freeChecksPerDay + ' free checks left today. The example is always free.');
    }
    const limit = plan === 'team' ? C.teamBatchLimit : C.freeBatchLimit;
    els.rankLimit.textContent = 'Up to ' + limit + ' at a time on your plan';
    renderPlans();
    renderKeyStatus();
  }
  function applyLicense(res) {
    license = res;
    plan = res.plan;
    expiredNote = '';
    updatePlanUi();
    if (lastReport) renderCheck(lastReport.rep, lastReport.example);
    if (rankResult) renderRank();
  }

  // ------------------------------------------------------------------ router
  const VIEWS = ['check', 'rank', 'pricing', 'policies'];
  function route(moveFocus) {
    const h = location.hash.replace(/^#/, '');
    const v = VIEWS.indexOf(h) >= 0 ? h : 'check';
    VIEWS.forEach((n) => { $('#view-' + n).hidden = n !== v; });
    $$('.nav a').forEach((a) => a.setAttribute('aria-current', a.getAttribute('data-view') === v ? 'page' : 'false'));
    view = v;
    if (v === 'rank' && !rankResult) showRankExample();
    if (v === 'policies') renderPolicy();
    if (moveFocus) {
      window.scrollTo(0, 0);
      const h1 = $('#view-' + v + ' h1');
      h1.tabIndex = -1;
      h1.focus({ preventScroll: true });
    }
  }

  // ------------------------------------------------------------------ report
  function fmtYears(y) {
    if (y == null) return 'not stated';
    if (y < 1) { const m = Math.round(y * 12); return m + (m === 1 ? ' month' : ' months'); }
    return (Math.round(y * 10) / 10) + (y === 1 ? ' year' : ' years');
  }
  function verdict(rep) {
    const req = rep.skills.filter((s) => s.level !== 'preferred' && s.level !== 'info');
    const miss = req.filter((s) => s.status === 'missing').length;
    const lead = rep.score >= 80 ? 'Ready to send. Look through the few fixes below first.'
      : rep.score >= 65 ? 'Close. The fixes below can lift it into the strong range.'
        : rep.score >= 50 ? 'Tailor it before you apply. Start with the first fixes below.'
          : 'This job asks for a different profile. Apply only if you have skills the resume does not show yet.';
    return lead + (req.length ? ' Missing ' + miss + ' of ' + req.length + ' required skills.' : '');
  }
  function chip(cls, text, note) {
    return '<span class="chip ' + cls + '">' + esc(text) + (note ? ' <em>' + esc(note) + '</em>' : '') + '</span>';
  }
  function skillChips(rep) {
    const have = [], near = [], miss = [];
    rep.skills.forEach((s) => {
      const opt = s.level === 'preferred' ? 'nice to have' : '';
      if (s.status === 'matched') have.push(chip('have', s.skill, opt));
      else if (s.status === 'listed') have.push(chip('have', s.skill, 'only in skills list'));
      else if (s.status === 'implied') near.push(chip('near', s.skill, 'you list ' + s.via));
      else if (s.status === 'related') near.push(chip('near', s.label, 'you have ' + s.via));
      else miss.push(chip('miss', s.label, opt));
    });
    const group = (title, list) => (list.length ? '<div class="group"><h3>' + title + ' (' + list.length + ')</h3><div class="chips">' + list.join('') + '</div></div>' : '');
    if (!rep.skills.length) return '<p class="sub">No known skills were found in this job post, so the score leans on its key terms.</p>';
    return group('Missing', miss) + group('Close match', near) + group('You have it', have);
  }
  function fixItems(items) {
    if (!items.length) return '';
    if (items.some((i) => i.length > 32)) return '<ul class="fix-items">' + items.map((i) => '<li>' + esc(i) + '</li>').join('') + '</ul>';
    return '<div class="chips">' + items.map((i) => chip('', i)).join('') + '</div>';
  }
  function placeholders(t) {
    return esc(t).replace(/\[(?:N|X)\]|\[add the result[^\]]*\]/g, (m) => '<mark>' + m + '</mark>');
  }
  function rewriteLimit() { return isPaid() ? Infinity : 2; }

  function reportHtml(rep, opts) {
    opts = opts || {};
    const parts = rep.parts.filter((p) => p.score != null);
    const low = Math.min.apply(null, parts.map((p) => p.score));
    const exp = rep.requirements.experience, edu = rep.requirements.education;
    const lim = rewriteLimit();
    const rws = rep.rewrites.slice(0, lim);
    const out = [];
    if (opts.example) out.push('<p class="example">Example report for a made-up resume and job post. Replace them with yours above.</p>');
    if (opts.candidate) out.push('<h2>' + esc(opts.candidate) + '</h2>');
    out.push('<div class="head"><div class="score" role="img" aria-label="Match score ' + rep.score + ' out of 100">' + rep.score + '<small>/100</small></div>' +
      '<div><p class="grade">' + esc(rep.grade) + (rep.jdTitle ? ' <span class="sub">for ' + esc(rep.jdTitle) + '</span>' : '') + '</p><p class="verdict">' + esc(verdict(rep)) + '</p></div>' +
      '<div class="scale" aria-hidden="true"><span style="width:50%">Low</span><span style="width:15%">Fair</span><span style="width:15%">Good</span><span style="width:20%">Strong</span><i style="left:' + rep.score + '%"></i></div></div>');
    out.push('<div class="parts">' + parts.map((p) => '<div class="part' + (p.score === low && low < 70 ? ' low' : '') + '"><span class="lbl">' + esc(p.label) + '</span><b>' + p.score + '</b><div class="track"><i style="width:' + p.score + '%"></i></div></div>').join('') + '</div>');
    out.push('<div class="cols"><div class="sec"><h2>Fix these first</h2>' + (rep.fixes.length ? '<ol class="fixes">' + rep.fixes.map((f) =>
      '<li><b>' + esc(f.title) + '</b><span class="imp ' + f.impact + '">' + (f.impact === 'high' ? 'High impact' : f.impact === 'medium' ? 'Medium impact' : 'Small gain') + '</span><p>' + esc(f.detail) + '</p>' +
      fixItems(f.items) + '</li>').join('') + '</ol>' : '<p class="sub">Nothing important to fix.</p>') + '</div>' +
      '<div class="sec"><h2>Skills the job asks for</h2>' + skillChips(rep) +
      (rep.keywords.length ? '<div class="group"><h3>Key terms in this job</h3><div class="chips">' + rep.keywords.map((k) => chip(k.status === 'matched' ? 'have' : k.status === 'partial' ? 'near' : 'miss', k.term)).join('') + '</div></div>' : '') +
      '</div></div>');
    out.push('<div class="cols"><div class="sec"><h2>Resume checks</h2><div class="rows">' + rep.checks.filter((c) => c.w > 0).map((c) =>
      '<div class="row">' + ICON[c.status] + '<b><span class="sr">' + STATUS_WORD[c.status] + ': </span>' + esc(c.label) + '</b><p>' + esc(c.detail) + '</p></div>').join('') + '</div></div>' +
      '<div class="sec"><h2>Experience and education</h2><div class="req">' +
      '<div><span class="sub">Experience asked</span><b>' + (exp ? (exp.required === 0 ? 'Freshers welcome' : exp.required + '+ years') : 'Not stated') + '</b>' +
      (exp ? '<span class="sub">Your resume shows ' + esc(fmtYears(exp.found)) + (exp.ok ? '' : '. Below what is asked.') + '</span>' : '') + '</div>' +
      '<div><span class="sub">Education asked</span><b>' + (edu ? esc(edu.required) : 'Not stated') + '</b>' +
      (edu ? '<span class="sub">Your resume shows ' + esc(edu.found || 'no degree') + '</span>' : '') + '</div></div>' +
      '<h2>Stronger bullet points</h2>' +
      (rep.rewrites.length ? '<p class="sub">Replace each [N] or [X] with your real number, and keep only what is true.</p><div class="rws">' + rws.map((w, i) =>
        '<div class="rw"><span class="was">' + esc(w.before) + '</span><span class="now">' + placeholders(w.after) + '</span><button type="button" class="btn ghost small" data-copy-rw="' + i + '">Copy</button></div>').join('') + '</div>' +
        (rep.rewrites.length > rws.length ? '<p class="lock">Pro shows all ' + rep.rewrites.length + ' rewrites for this resume. <a href="#pricing">See plans</a></p>' : '')
        : '<p class="sub">Your bullets already start with action verbs and show numbers.</p>') +
      '</div></div>');
    const acts = ['<button type="button" class="btn ghost" data-act="copy-report">Copy report</button>'];
    if (!framed && isPaid()) acts.push('<button type="button" class="btn ghost" data-act="print">Print or save as PDF</button>');
    if (shareUrl && !opts.candidate) acts.push('<a class="btn ghost" href="https://wa.me/?text=' + encodeURIComponent('Check how well your resume matches a job with ' + C.brand + '. It runs in your browser and never uploads your resume: ' + shareUrl) + '" target="_blank" rel="noopener">Share ' + esc(C.brand) + ' on WhatsApp</a>');
    out.push('<div class="acts no-print">' + acts.join('') + '</div>');
    out.push('<p class="honest">A score is a guide, not a promise. Recruiters and hiring software differ, and no tool can guarantee a shortlist.</p>');
    return out.join('');
  }

  function renderCheck(rep, example) {
    lastReport = { rep: rep, example: example };
    els.report.innerHTML = reportHtml(rep, { example: example });
  }
  function emptyReport(text) {
    lastReport = null;
    els.report.innerHTML = '<p class="sub">' + esc(text) + '</p>';
  }
  function reportTextFor(rep) {
    const lim = rewriteLimit();
    return E.reportText(Object.assign({}, rep, { rewrites: rep.rewrites.slice(0, lim) }), C.brand);
  }

  // ------------------------------------------------------------------ clipboard
  async function copyText(text, btn) {
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try { ok = document.execCommand('copy'); } catch (e2) { ok = false; }
      ta.remove();
    }
    if (btn) {
      const old = btn.textContent;
      btn.textContent = ok ? 'Copied' : 'Copy failed. Select and copy by hand';
      setTimeout(() => { btn.textContent = old; }, 1800);
    }
    return ok;
  }

  // ------------------------------------------------------------------ check view
  function showMsg(el, html) { el.innerHTML = html; el.hidden = !html; }
  function metaFor(el, metaEl, source) {
    const n = words(el.value);
    metaEl.textContent = n ? (source ? source + ', ' : '') + n + ' words' : '';
  }
  let saveTimer = 0;
  function saveDraftNow() { clearTimeout(saveTimer); draft.set({ r: els.resume.value, j: els.jd.value, rj: els.rankJd.value }); }
  function saveDraft() { clearTimeout(saveTimer); saveTimer = setTimeout(saveDraftNow, 300); }
  const isExampleInput = () => els.resume.value.trim() === E.SAMPLE_RESUME.trim() && els.jd.value.trim() === E.SAMPLE_JD.trim();

  function runCheck() {
    showMsg(els.checkMsg, '');
    const example = isExampleInput();
    const key = hash(els.resume.value + '\u0000' + els.jd.value);
    const repeat = usageToday().last === key;
    if (!isPaid() && !example && !repeat && checksLeft() <= 0) {
      showMsg(els.checkMsg, 'You have used today\'s ' + C.freeChecksPerDay + ' free checks. They reset tomorrow, or go unlimited with Pro for \u20B9' + money(C.prices.pro) + ' a month. <a href="#pricing">See plans</a>');
      return;
    }
    const rep = E.analyze(els.resume.value, els.jd.value);
    if (rep.error) { showMsg(els.checkMsg, esc(rep.message)); return; }
    if (!isPaid() && !example) countCheck(key);
    renderCheck(rep, example);
    updatePlanUi();
    els.report.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  function loadExample(run) {
    els.resume.value = E.SAMPLE_RESUME;
    els.jd.value = E.SAMPLE_JD;
    metaFor(els.resume, els.resumeMeta, 'Example');
    metaFor(els.jd, els.jdMeta, 'Example');
    saveDraft();
    if (run) renderCheck(E.analyze(E.SAMPLE_RESUME, E.SAMPLE_JD), true);
  }
  function readInto(file, target, meta, msgEl) {
    meta.textContent = 'Reading ' + file.name + '...';
    showMsg(msgEl, '');
    return F.readFile(file).then((text) => {
      target.value = E.normalize(text);
      metaFor(target, meta, file.name);
      saveDraft();
    }, (err) => {
      meta.textContent = '';
      showMsg(msgEl, esc(err && err.userMessage ? err.userMessage : 'Could not read ' + file.name + '. Paste the text instead.'));
    });
  }
  function dropZone(zone, onFiles) {
    ['dragenter', 'dragover'].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.add('over'); }));
    ['dragleave', 'drop'].forEach((t) => zone.addEventListener(t, () => zone.classList.remove('over')));
    zone.addEventListener('drop', (e) => {
      e.preventDefault();
      const files = e.dataTransfer && e.dataTransfer.files;
      if (files && files.length) onFiles(Array.prototype.slice.call(files));
    });
  }

  // ------------------------------------------------------------------ rank view
  const SAMPLE_BATCH = [
    { name: 'aarav-sharma.pdf', text: E.SAMPLE_RESUME },
    { name: 'priya-nair.docx', text: [
      'Priya Nair', 'Bengaluru | +91 55555 04321 | priya.sample@example.com | linkedin.com/in/priya-sample | github.com/priya-sample', '',
      'Summary', 'Data analyst with 1.5 years of experience in online grocery analytics.', '',
      'Skills', 'SQL (PostgreSQL, MySQL), Python (Pandas), Power BI, Tableau, Excel (Pivot Tables, VLOOKUP), Statistics, A/B Testing, Google Analytics', '',
      'Experience', 'Data Analyst | Quickbasket | Jul 2024 - Present',
      '\u2022 Wrote 40+ SQL queries in PostgreSQL to clean order and delivery data for weekly MIS reports',
      '\u2022 Built 5 Power BI dashboards for sales and customer retention, used daily by 30 managers',
      '\u2022 Ran 8 A/B tests on checkout changes; one lifted conversion by 4.2%',
      '\u2022 Automated weekly reporting with Python and Pandas, saving 6 hours a week', '',
      'Data Analyst Intern | Freshcart | Jan 2024 - Jun 2024',
      '\u2022 Used hypothesis testing to check a new delivery slot; it cut late orders by 9%', '',
      'Education', 'B.Sc Statistics | Sample University | 2020 - 2023'].join('\n') },
    { name: 'neha-joshi.txt', text: [
      'Neha Joshi', 'Pune | +91 55555 09876 | neha.sample@example.com', '',
      'Profile', 'MIS executive moving into data analysis.', '',
      'Skills', 'Excel (Pivot Tables, VLOOKUP, Macros), SQL, Power BI, Tally', '',
      'Experience', 'MIS Executive | Sample Logistics | Aug 2022 - Present',
      '\u2022 Prepared daily MIS reports in Excel for 14 warehouses',
      '\u2022 Built a Power BI dashboard for delivery delays used by the operations head',
      '\u2022 Wrote SQL queries to pull shipment data, cutting report time from 3 hours to 40 minutes', '',
      'Education', 'B.Com | Sample College, Pune | 2019 - 2022'].join('\n') }
  ];
  function showRankExample() {
    if (!els.rankJd.value.trim()) els.rankJd.value = E.SAMPLE_JD;
    rankResult = E.rank(SAMPLE_BATCH, els.rankJd.value);
    rankIsExample = true;
    metaFor(els.rankJd, $('#rank-jd-meta'));
    renderRank();
  }
  function listFiles() {
    if (!rankFiles.length) { els.rankList.innerHTML = ''; return; }
    const shown = rankFiles.slice(0, 6).map((f) => '<li>' + esc(f.name) + '</li>').join('');
    els.rankList.innerHTML = '<b>' + rankFiles.length + (rankFiles.length === 1 ? ' file' : ' files') + ' chosen</b><ul>' + shown + '</ul>' +
      (rankFiles.length > 6 ? '<span class="sub">and ' + (rankFiles.length - 6) + ' more</span>' : '');
  }
  function addRankFiles(list) {
    list.forEach((f) => { if (!rankFiles.some((g) => g.name === f.name && g.size === f.size)) rankFiles.push(f); });
    listFiles();
    showMsg(els.rankMsg, '');
  }
  async function runRank() {
    showMsg(els.rankMsg, '');
    if (words(els.rankJd.value) < 15) { showMsg(els.rankMsg, 'Paste the full job post first.'); return; }
    if (!rankFiles.length) { showMsg(els.rankMsg, 'Choose the resume files to rank.'); return; }
    const limit = plan === 'team' ? C.teamBatchLimit : C.freeBatchLimit;
    const files = rankFiles.slice(0, limit);
    const btn = $('#rank-btn');
    btn.disabled = true;
    els.rankProgress.hidden = false;
    const bar = els.rankProgress.firstElementChild;
    const items = [];
    for (let i = 0; i < files.length; i++) {
      els.rankNote.textContent = 'Reading ' + (i + 1) + ' of ' + files.length + ': ' + files[i].name;
      bar.style.width = Math.round(100 * i / files.length) + '%';
      try { items.push({ name: files[i].name, text: await F.readFile(files[i]) }); }
      catch (e) { items.push({ name: files[i].name, text: '', error: e && e.userMessage ? e.userMessage : 'Could not read this file.' }); }
      await new Promise((r) => setTimeout(r, 0));
    }
    bar.style.width = '100%';
    const res = E.rank(items.filter((x) => !x.error), els.rankJd.value);
    items.filter((x) => x.error).forEach((x) => res.rows.push({ file: x.name, name: x.name, error: x.error, score: -1 }));
    rankResult = res;
    rankIsExample = false;
    btn.disabled = false;
    els.rankProgress.hidden = true;
    const bad = res.rows.filter((x) => x.error).length, good = res.rows.length - bad;
    let note = 'Ranked ' + good + (good === 1 ? ' resume' : ' resumes') + (bad ? '; ' + bad + ' could not be used' : '') + '.';
    if (rankFiles.length > limit) {
      note += ' Used the first ' + limit + ' of ' + rankFiles.length + ' files.' + (plan === 'team' ? '' : ' Team ranks up to ' + C.teamBatchLimit + ' at a time.');
    }
    els.rankNote.textContent = note;
    renderRank();
    els.rankOut.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  function renderRank() {
    const r = rankResult;
    if (!r) return;
    const ok = r.rows.filter((x) => !x.error);
    const head = ['#', 'Candidate', 'Score', 'Skills', 'Missing required skills', 'Contact', 'Experience', ''];
    let n = 0;
    const rows = r.rows.map((x, i) => {
      if (x.error) return '<tr class="err"><td data-l="#"></td><td data-l="Candidate">' + esc(x.file) + '</td><td data-l="Problem" colspan="6">' + esc(x.error) + '</td></tr>';
      n++;
      const contact = [x.email, x.phone].filter(Boolean).map(esc).join('<br>');
      return '<tr><td data-l="#">' + n + '</td><td data-l="Candidate" class="cand"><b>' + esc(x.name) + '</b><br><span class="sub">' + esc(x.file) + '</span></td>' +
        '<td data-l="Score" class="num">' + x.score + '</td><td data-l="Skills">' + (x.skills == null ? '' : x.skills + '%') + '</td>' +
        '<td data-l="Missing">' + (x.missing.length ? esc(x.missing.slice(0, 5).join(', ')) + (x.missing.length > 5 ? ' and ' + (x.missing.length - 5) + ' more' : '') : 'None') + '</td>' +
        '<td data-l="Contact">' + contact + '</td><td data-l="Experience">' + esc(fmtYears(x.years)) + '</td>' +
        '<td data-l=""><button type="button" class="btn ghost small" data-cand="' + i + '">Report</button></td></tr>';
    }).join('');
    const cov = r.coverage.map((c) => '<div class="cv' + (c.pct < 50 ? ' miss' : '') + '"><span>' + esc(c.label) + (c.level === 'preferred' ? ' <span class="sub">(nice to have)</span>' : '') + '</span>' +
      '<div class="track"><i style="width:' + c.pct + '%"></i></div><span>' + c.have + ' of ' + c.total + '</span></div>').join('');
    const team = plan === 'team';
    const acts = team
      ? '<button type="button" class="btn ghost" data-act="copy-csv">Copy as CSV</button>' + (framed ? '' : '<button type="button" class="btn ghost" data-act="download-csv">Download CSV</button>')
      : '<p class="lock">Spreadsheet export and up to ' + C.teamBatchLimit + ' resumes at a time are part of Team. <a href="#pricing">See plans</a></p>';
    els.rankOut.innerHTML =
      (rankIsExample ? '<p class="example">Example: three made-up resumes ranked for the example job. Choose your own files above.</p>' : '') +
      '<div class="sec"><h2>Ranking</h2><p class="sub">' + ok.length + (ok.length === 1 ? ' resume' : ' resumes') + ' ranked by match score' + (r.jdTitle ? ' for ' + esc(r.jdTitle) : '') + '.</p>' +
      '<div class="scroll"><table class="stack"><thead><tr>' + head.map((h) => '<th>' + h + '</th>').join('') + '</tr></thead><tbody>' + rows + '</tbody></table></div></div>' +
      (cov ? '<div class="sec"><h2>Who has each skill</h2><p class="sub">Share of candidates who have each skill the job asks for. Low bars are the hard-to-find skills.</p><div class="cov">' + cov + '</div></div>' : '') +
      '<div class="acts no-print">' + acts + '</div><div id="cand"></div>';
  }
  function showCandidate(i) {
    const x = rankResult && rankResult.rows[i];
    if (!x || !x.report) return;
    const box = $('#cand');
    box.className = 'sec';
    box.innerHTML = reportHtml(x.report, { candidate: x.name });
    box.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  function downloadCsv() {
    const blob = new Blob(['\uFEFF' + E.csv(rankResult)], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'siftcv-ranking-' + Lic.localDate() + '.csv';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  // ------------------------------------------------------------------ pricing and keys
  function contactLinks() {
    const out = [];
    if (C.whatsappNumber) out.push('<a href="https://wa.me/' + esc(C.whatsappNumber) + '?text=' + encodeURIComponent('Hi, I want ' + C.brand + ' Pro') + '" target="_blank" rel="noopener">WhatsApp +' + esc(C.whatsappNumber) + '</a>');
    if (C.supportEmail) out.push('email <a href="mailto:' + esc(C.supportEmail) + '">' + esc(C.supportEmail) + '</a>');
    return out.join(' or ');
  }
  function payBlock(id) {
    const amount = C.prices[id], name = planName(id), link = (C.paymentLinks || {})[id], contact = contactLinks();
    if (link) return '<div class="pay"><a class="btn primary" href="' + esc(link) + '" target="_blank" rel="noopener">Pay \u20B9' + money(amount) + '</a><span>You get your key by email or WhatsApp after paying.</span></div>';
    if (C.upiId) {
      const upi = 'upi://pay?pa=' + encodeURIComponent(C.upiId) + '&pn=' + encodeURIComponent(C.upiName || C.brand) + '&am=' + amount + '&cu=INR&tn=' + encodeURIComponent(C.brand + ' ' + name);
      return '<div class="pay"><a class="btn primary" href="' + esc(upi) + '">Pay \u20B9' + money(amount) + ' by UPI</a>' +
        '<span>UPI ID: <b>' + esc(C.upiId) + '</b> <button type="button" class="btn ghost small" data-copy="' + esc(C.upiId) + '">Copy UPI ID</button></span>' +
        '<span>After paying, send the payment screenshot' + (contact ? ' on ' + contact : '') + ' and you will get your key.</span></div>';
    }
    return '<div class="pay"><span>Paid plans open soon.' + (contact ? ' Message us for early access: ' + contact + '.' : '') + '</span></div>';
  }
  function renderPlans() {
    const P = [
      { id: 'free', price: 0, items: [C.freeChecksPerDay + ' resume checks a day', 'Full match report and resume checks', '2 bullet rewrites per report', 'Rank up to ' + C.freeBatchLimit + ' resumes at a time'] },
      { id: 'pro', price: C.prices.pro, items: ['Unlimited resume checks', 'All bullet rewrites', 'Print or save the report as PDF', 'For job seekers'] },
      { id: 'team', price: C.prices.team, items: ['Rank up to ' + C.teamBatchLimit + ' resumes at a time', 'See who has each skill across candidates', 'Export the ranking as a spreadsheet', 'Everything in Pro', 'For recruiters, placement cells and institutes'] }
    ];
    els.plans.innerHTML = P.map((p) => '<div class="plan"><h2>' + planName(p.id) + '</h2>' +
      '<p class="price">\u20B9' + money(p.price) + (p.price ? ' <small>a month</small>' : '') + '</p>' +
      '<ul>' + p.items.map((i) => '<li>' + esc(i) + '</li>').join('') + '</ul>' +
      (plan === p.id ? '<p class="current">Your plan' + (license && p.id !== 'free' ? ' until ' + esc(license.exp) : '') + '</p>' : p.id === 'free' ? '' : payBlock(p.id)) +
      '</div>').join('');
    const bulk = $('#faq-bulk');
    if (bulk) {
      const contact = contactLinks();
      bulk.innerHTML = 'The Team plan ranks up to ' + C.teamBatchLimit + ' resumes at a time and exports the results as a spreadsheet. ' +
        (contact ? 'For a quote, an invoice or payment by bank transfer: ' + contact + '.' : 'Quotes, invoices and bank transfer can be arranged once contact details are set up.');
    }
  }
  function renderKeyStatus() {
    if (license) {
      els.keyStatus.textContent = planName(license.plan) + ' is on in this browser until ' + license.exp + (license.to ? ', licensed to ' + license.to : '') + '.';
      els.keyRemove.hidden = false;
    } else {
      els.keyStatus.textContent = 'After you pay you get a license key. Paste it here to switch on your plan in this browser.';
      els.keyRemove.hidden = true;
    }
  }
  async function activate(key, quiet) {
    const res = await Lic.check(key, C.licensePublicKey, { revoked: C.revokedLicenseIds });
    if (res.ok) {
      store.set('license', key.replace(/\s+/g, ''));
      applyLicense(res);
      if (!quiet) showKeyMsg(planName(res.plan) + ' is on until ' + res.exp + '. Thank you!', false);
    } else {
      if (quiet && res.expired) {
        expiredNote = 'Your ' + planName(res.plan) + ' key ended on ' + res.exp + '. Renew it on the Pricing page.';
        updatePlanUi();
      }
      if (!quiet) showKeyMsg(res.reason, true);
    }
    return res;
  }
  function showKeyMsg(text, isErr) {
    els.keyMsg.textContent = text;
    els.keyMsg.classList.toggle('err', !!isErr);
    els.keyMsg.hidden = !text;
  }

  // ------------------------------------------------------------------ policies
  function renderPolicy() {
    const name = C.businessName || C.brand, contact = [];
    if (C.businessName) contact.push('<li>' + esc(C.businessName) + (C.businessAddress ? ', ' + esc(C.businessAddress) : '') + '</li>');
    if (C.supportEmail) contact.push('<li>Email: <a href="mailto:' + esc(C.supportEmail) + '">' + esc(C.supportEmail) + '</a></li>');
    if (C.whatsappNumber) contact.push('<li>WhatsApp: <a href="https://wa.me/' + esc(C.whatsappNumber) + '" target="_blank" rel="noopener">+' + esc(C.whatsappNumber) + '</a></li>');
    els.policy.innerHTML =
      '<h2>Privacy</h2>' +
      '<p>' + esc(C.brand) + ' reads, matches and scores resumes and job posts inside your browser. They are not uploaded, not stored on a server and not shared.</p>' +
      '<p>This browser keeps a few small items on your device: your license key, today\'s count of free checks and, until you close the tab, the text you typed. Clearing your browser data removes them. The app sets no cookies and uses no analytics. The website host may keep standard access logs, such as IP addresses, for security.</p>' +
      '<p>When you buy a plan, the payment provider handles the payment. We receive your name, contact details and payment reference so we can send your key and help you.</p>' +
      '<h2>Terms</h2>' +
      '<p>The match score and suggestions are guidance only. They do not guarantee an interview, a shortlist or a job. You are responsible for keeping your resume truthful: add only skills, numbers and results that are true.</p>' +
      '<p>A Pro key is for one person. A Team key is for one organisation. Please do not share or resell keys; a shared key may be cancelled. The service is provided as it is, and we may improve or change it over time.</p>' +
      '<h2>Refunds and cancellation</h2>' +
      '<p>Plans are paid monthly or yearly and do not renew on their own. If a paid plan does not work for you, contact us within ' + esc(C.refundDays) + ' days of paying for a full refund to the original payment method.</p>' +
      '<h2>Contact</h2>' +
      (contact.length ? '<ul>' + contact.join('') + '</ul>' : '<p>Contact details for ' + esc(name) + ' are being set up.</p>');
  }

  // ------------------------------------------------------------------ events
  function bind() {
    window.addEventListener('hashchange', () => route(true));
    window.addEventListener('pagehide', saveDraftNow);
    $('#check-form').addEventListener('submit', (e) => { e.preventDefault(); runCheck(); });
    $('#example-btn').addEventListener('click', () => { showMsg(els.checkMsg, ''); loadExample(true); });
    $('#clear-btn').addEventListener('click', () => {
      els.resume.value = ''; els.jd.value = '';
      metaFor(els.resume, els.resumeMeta); metaFor(els.jd, els.jdMeta);
      saveDraft(); showMsg(els.checkMsg, '');
      emptyReport('Paste a resume and a job post above, then press Check match.');
      els.resume.focus();
    });
    $('#resume-pick').addEventListener('click', () => els.resumeFile.click());
    els.resumeFile.addEventListener('change', () => {
      const f = els.resumeFile.files[0];
      if (f) readInto(f, els.resume, els.resumeMeta, els.checkMsg);
      els.resumeFile.value = '';
    });
    dropZone(els.resume.closest('.panel'), (files) => readInto(files[0], els.resume, els.resumeMeta, els.checkMsg));
    els.resume.addEventListener('input', () => { metaFor(els.resume, els.resumeMeta); saveDraft(); });
    els.jd.addEventListener('input', () => { metaFor(els.jd, els.jdMeta); saveDraft(); });
    els.rankJd.addEventListener('input', () => { metaFor(els.rankJd, $('#rank-jd-meta')); saveDraft(); });

    $('#rank-form').addEventListener('submit', (e) => { e.preventDefault(); runRank(); });
    $('#rank-pick').addEventListener('click', () => els.rankFile.click());
    els.rankFile.addEventListener('change', () => { addRankFiles(Array.prototype.slice.call(els.rankFile.files)); els.rankFile.value = ''; });
    dropZone($('#rank-drop').closest('.panel'), addRankFiles);
    $('#rank-clear').addEventListener('click', () => { rankFiles = []; listFiles(); els.rankNote.textContent = ''; });

    $('#key-form').addEventListener('submit', (e) => { e.preventDefault(); if (els.keyInput.value.trim()) activate(els.keyInput.value.trim(), false); });
    els.keyRemove.addEventListener('click', () => {
      store.del('license'); license = null; plan = 'free'; expiredNote = '';
      updatePlanUi();
      if (lastReport) renderCheck(lastReport.rep, lastReport.example);
      if (rankResult) renderRank();
      showKeyMsg('Key removed from this browser. You can paste it again at any time.', false);
    });

    document.addEventListener('click', (e) => {
      const t = e.target.closest('button, a');
      if (!t) return;
      if (t.hasAttribute('data-copy')) copyText(t.getAttribute('data-copy'), t);
      else if (t.hasAttribute('data-copy-rw')) {
        const box = t.closest('#cand') ? (rankResult && rankResult.rows[Number($('#cand').getAttribute('data-i'))]) : null;
        const rep = box ? box.report : lastReport && lastReport.rep;
        if (rep) copyText(rep.rewrites[Number(t.getAttribute('data-copy-rw'))].after, t);
      } else if (t.hasAttribute('data-cand')) {
        $('#cand').setAttribute('data-i', t.getAttribute('data-cand'));
        showCandidate(Number(t.getAttribute('data-cand')));
      } else if (t.getAttribute('data-act') === 'copy-report') {
        const inCand = t.closest('#cand');
        const rep = inCand ? rankResult.rows[Number($('#cand').getAttribute('data-i'))].report : lastReport && lastReport.rep;
        if (rep) copyText(reportTextFor(rep), t);
      } else if (t.getAttribute('data-act') === 'print') window.print();
      else if (t.getAttribute('data-act') === 'copy-csv') copyText(E.csv(rankResult), t);
      else if (t.getAttribute('data-act') === 'download-csv') downloadCsv();
    });
  }

  // ------------------------------------------------------------------ start
  function start(hot) {
    $$('.brand-name').forEach((el) => { el.textContent = C.brand; });
    $('#foot-brand').textContent = '\u00A9 ' + new Date().getFullYear() + ' ' + (C.businessName || C.brand) + '. Runs in your browser; resumes are never uploaded.';
    if (C.brand !== 'SiftCV') document.title = C.brand + ' resume match';
    bind();
    const saved = hot && (hot.r || hot.j) ? hot : draft.get();
    if (saved && (saved.r || saved.j)) {
      els.resume.value = saved.r || ''; els.jd.value = saved.j || '';
      if (saved.rj) els.rankJd.value = saved.rj;
      metaFor(els.resume, els.resumeMeta); metaFor(els.jd, els.jdMeta);
      if (isExampleInput()) renderCheck(E.analyze(E.SAMPLE_RESUME, E.SAMPLE_JD), true);
      else if (usageToday().last === hash(els.resume.value + '\u0000' + els.jd.value) || isPaid()) {
        const rep = E.analyze(els.resume.value, els.jd.value);
        if (rep.error) emptyReport('Press Check match to see the report.'); else renderCheck(rep, false);
      } else emptyReport('Press Check match to see the report.');
    } else loadExample(true);
    updatePlanUi();
    route(false);
    if (hot && hot.v && VIEWS.indexOf(hot.v) >= 0 && !location.hash) { location.hash = hot.v; }
    const savedKey = store.get('license', null);
    if (savedKey) activate(savedKey, true);
    if ('serviceWorker' in navigator && !framed && (location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1')) {
      navigator.serviceWorker.register('sw.js').catch(() => { /* offline support is optional */ });
    }
  }

  const hotApi = window.claude && window.claude.hot;
  if (hotApi && hotApi.snapshot) hotApi.snapshot(() => ({ r: els.resume.value, j: els.jd.value, rj: els.rankJd.value, v: view }));
  if (hotApi && hotApi.ready) hotApi.ready(start);
  else start((hotApi && hotApi.data) || {});
})();
