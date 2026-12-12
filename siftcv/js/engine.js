/* SiftCV matching engine.
   Compares a resume with a job description and explains the gap.
   Everything runs on the user's device: no network, no storage.
   Works as a browser script (window.SiftEngine) and in Node (require). */
(function (root) {
  'use strict';

  var Skills = (typeof module === 'object' && module.exports) ? require('./skills.js') : root.SiftSkills;

  // ---------------------------------------------------------------- categories
  var CAT = {
    lang: ['Programming', 1], web: ['Web', 1], mobile: ['Mobile', 1], db: ['Databases', 1],
    cloud: ['Cloud and DevOps', 1], tool: ['Developer tools', 0.8], data: ['Data and analytics', 1],
    ml: ['AI and machine learning', 1], core: ['CS fundamentals', 0.9], test: ['Testing', 1],
    sec: ['Security and IT', 1], eng: ['Engineering', 1], ops: ['Operations', 1],
    biz: ['Finance and business', 1], hr: ['HR', 1], mkt: ['Marketing and sales', 1],
    pm: ['Product and projects', 0.8], design: ['Design', 1], edu: ['Teaching', 1],
    office: ['Office tools', 0.8], health: ['Healthcare', 1], human: ['Languages', 0.7], soft: ['Soft skills', 0.35]
  };
  var TECH = ['lang', 'web', 'mobile', 'db', 'cloud', 'tool', 'data', 'ml', 'core', 'test', 'sec'];

  // ---------------------------------------------------------------- text helpers
  function normalize(raw) {
    var t = String(raw == null ? '' : raw);
    t = t.replace(/\r\n?|\f|\v/g, '\n')
      .replace(/[\u2018\u2019\u201B\u2032\u00B4`]/g, "'")
      .replace(/[\u201C\u201D\u2033]/g, '"')
      .replace(/[\u2010-\u2015\u2212]/g, '-')
      .replace(/[\u00A0\u2000-\u200A\u202F\u205F\u3000]/g, ' ')
      .replace(/[\u200B-\u200D\u2060\uFEFF\u00AD]/g, '')
      .replace(/\t/g, ' ')
      // bullet glyphs (including Word's private-use bullets) start a new line
      .replace(/ *[\u2022\u25CF\u25AA\u25A0\u25E6\u2023\u2043\u27A2\u27A4\u2713\u2714\u25BA\u25B8\u25C6\u25CB\u2756\u29BF\uF0B7\uF0A7\uF076\uF0D8\uF0FC] */g, function (m, off, str) {
        return off === 0 || str.charAt(off - 1) === '\n' ? '\u2022 ' : '\n\u2022 ';
      })
      .replace(/ {2,}/g, ' ');
    t = t.split('\n').map(function (s) {
      // a middle dot or a lone "o" at the start of a line is a bullet too (PDF exports of Word lists)
      return s.trim().replace(/^[\u00B7\u2219]\s*/, '\u2022 ').replace(/^o\s+(?=[A-Z])/, '\u2022 ');
    }).join('\n');
    return t.replace(/\n{3,}/g, '\n\n').trim();
  }

  function words(s) { return (String(s).match(/[A-Za-z0-9][A-Za-z0-9'+#.&/-]*/g) || []).length; }
  function cap(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }
  function round(x) { return Math.round(x); }
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function uniq(a) { var s = {}, o = []; a.forEach(function (x) { if (!s[x]) { s[x] = 1; o.push(x); } }); return o; }

  var EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
  var URL_RE = /\b(?:https?:\/\/|www\.)\S+|\b(?:linkedin\.com|github\.com|gitlab\.com|behance\.net|dribbble\.com|kaggle\.com|medium\.com|leetcode\.com|[a-z0-9-]+\.(?:github\.io|vercel\.app|netlify\.app))\/?\S*/gi;
  function blank(s) { return s.replace(/[^\n]/g, ' '); }
  function maskNoise(t) { return t.replace(EMAIL_RE, blank).replace(URL_RE, blank); }

  function lineStarts(t) {
    var a = [0];
    for (var i = 0; i < t.length; i++) if (t.charCodeAt(i) === 10) a.push(i + 1);
    return a;
  }
  function lineOf(starts, pos) {
    var lo = 0, hi = starts.length - 1;
    while (lo < hi) { var mid = (lo + hi + 1) >> 1; if (starts[mid] <= pos) lo = mid; else hi = mid - 1; }
    return lo;
  }

  // ---------------------------------------------------------------- taxonomy
  var TAX = null;
  function key(s) { return String(s).toLowerCase().replace(/[\s-]+/g, ''); }
  function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  // Unicode-aware regexes where supported; a Latin-only fallback for very old browsers.
  function uRe(src, flags) {
    try { return new RegExp(src, flags + 'u'); }
    catch (e) { return new RegExp(src.split('\\p{L}\\p{N}').join('A-Za-z0-9\\u00C0-\\u024F'), flags); }
  }
  var WORDCH = uRe('[\\p{L}\\p{N}]', '');
  function isWord(c) {   // letters, digits, _ + # count as part of a word
    return (c >= 97 && c <= 122) || (c >= 65 && c <= 90) || (c >= 48 && c <= 57) || c === 95 || c === 43 || c === 35 ||
      (c > 127 && WORDCH.test(String.fromCharCode(c)));
  }
  function isSep(c) { return c === 32 || c === 10 || c === 45 || c === 9 || c === 13; }

  // Case-sensitive aliases: one small regex.
  function buildRe(list) {
    var seen = {}, pats = [];
    list.slice().sort(function (a, b) { return b.length - a.length; }).forEach(function (a) {
      var p = a.split(/\s+/).map(esc).join('[ \\t]+');   // never across a line break
      if (!seen[p]) { seen[p] = 1; pats.push(p); }
    });
    return uRe('(^|[^\\p{L}\\p{N}_+#])(' + pats.join('|') + ')(?=$|[^\\p{L}\\p{N}_+#])', 'g');
  }

  // Case-insensitive aliases: a character trie (one big regex was 16 ms per resume).
  // Spaces and hyphens inside an alias match any run of spaces or hyphens, or none,
  // so "power bi", "power-bi" and "powerbi" all match. Aliases of 4+ letters also
  // match a plural "s". At each position the longest match wins.
  function buildTrie(list) {
    var root = { k: {}, id: -1, pl: false };
    list.forEach(function (e) {
      e.aliases.forEach(function (a) {
        a = a.toLowerCase().trim();
        var node = root;
        a.split(/[\s-]+/).forEach(function (part, pi) {
          for (var i = 0; i < part.length; i++) {
            var ch = part.charAt(i), ed = node.k[ch], sep = pi > 0 && i === 0;
            if (!ed) ed = node.k[ch] = { n: { k: {}, id: -1, pl: false }, sep: sep };
            else if (sep) ed.sep = true;
            node = ed.n;
          }
        });
        node.id = e.id;
        if (a.length >= 4 && /[a-z]$/.test(a)) node.pl = true;
      });
    });
    return root;
  }
  function lowerSameLength(t) {
    var low = t.toLowerCase();
    if (low.length === t.length) return low;
    return t.split('').map(function (ch) { var l = ch.toLowerCase(); return l.length === 1 ? l : ch; }).join('');
  }
  function trieScan(text, root, found) {
    var low = lowerSameLength(text), n = low.length;
    for (var s = 0; s < n; s++) {
      if (s > 0 && isWord(low.charCodeAt(s - 1))) continue;
      if (!root.k[low.charAt(s)]) continue;
      var node = root, i = s, bestEnd = -1, bestId = -1;
      for (;;) {
        if (node.id >= 0) {
          if (i === n || !isWord(low.charCodeAt(i))) { bestEnd = i; bestId = node.id; }
          else if (node.pl && low.charCodeAt(i) === 115 && (i + 1 === n || !isWord(low.charCodeAt(i + 1)))) { bestEnd = i + 1; bestId = node.id; }
        }
        if (i >= n) break;
        var j = i, ed;
        while (j < n && isSep(low.charCodeAt(j))) j++;
        if (j > i) {
          ed = j < n ? node.k[low.charAt(j)] : null;
          if (!ed || !ed.sep) break;
          i = j + 1;
        } else {
          ed = node.k[low.charAt(i)];
          if (!ed) break;
          i++;
        }
        node = ed.n;
      }
      if (bestId >= 0) { found(bestId, s, bestEnd); s = bestEnd - 1; }
    }
  }

  function taxonomy() {
    if (TAX) return TAX;
    var list = [], byName = {};
    Skills.SKILLS.forEach(function (row, i) {
      var o = row[3] || {};
      if (!CAT[row[1]]) throw new Error('Unknown category ' + row[1] + ' for ' + row[0]);
      var e = {
        id: i, name: row[0], cat: row[1], aliases: row[2] || [], cs: o.cs || [], ctx: o.ctx || [],
        imp: o.imp || [], cc: o.cc || TECH, nx: o.nx ? new RegExp(o.nx, 'i') : null,
        w: o.w != null ? o.w : CAT[row[1]][1]
      };
      if (byName[e.name]) throw new Error('Duplicate skill ' + e.name);
      byName[e.name] = e;
      list.push(e);
    });
    function idOf(n) { if (!byName[n]) throw new Error('Unknown skill ' + n); return byName[n].id; }
    list.forEach(function (e) { e.impIds = e.imp.map(idOf); e.rel = []; });
    list.forEach(function (e) {           // everything a skill proves, following chains
      var seen = {}, stack = e.impIds.slice(), out = [];
      while (stack.length) {
        var x = stack.pop();
        if (seen[x] || x === e.id) continue;
        seen[x] = 1; out.push(x);
        stack.push.apply(stack, list[x].impIds);
      }
      e.proves = out;
    });
    Skills.GROUPS.forEach(function (g) {
      var ids = g.map(idOf);
      ids.forEach(function (a) { ids.forEach(function (b) { if (a !== b && list[a].rel.indexOf(b) < 0) list[a].rel.push(b); }); });
    });
    var ciMap = {}, csMap = {}, ci = [], cs = [];
    list.forEach(function (e) {
      e.aliases.forEach(function (a) {
        var k = key(a);
        if (ciMap[k] != null && ciMap[k] !== e.id) throw new Error('Alias "' + a + '" is used by ' + list[ciMap[k]].name + ' and ' + e.name);
        ciMap[k] = e.id;
        ci.push(a);
      });
      e.cs.forEach(function (a) { add(a, false); });
      e.ctx.forEach(function (a) { add(a, true); });
      function add(a, amb) {
        var k = a.replace(/\s+/g, ' ');
        if (csMap[k] && csMap[k].id !== e.id) throw new Error('Alias "' + a + '" clash');
        csMap[k] = { id: e.id, amb: amb };
        cs.push(a);
      }
    });
    TAX = { list: list, byName: byName, ciMap: ciMap, csMap: csMap, trie: buildTrie(list), csRe: buildRe(cs) };
    return TAX;
  }

  // Finds skill mentions. sectionOf(lineIndex) tells which resume section a line is in.
  function findSkills(text, sectionOf) {
    var t = taxonomy();
    var clean = maskNoise(text);
    var starts = lineStarts(clean);
    var hits = [], covered = new Uint8Array(clean.length + 1), m, s, e, ent;
    trieScan(clean, t.trie, function (id, s0, e0) {
      var en = t.list[id];
      if (en.nx && en.nx.test(clean.slice(e0, e0 + 16))) return;
      hits.push({ id: id, s: s0, e: e0, amb: false });
      for (var i = s0; i < e0; i++) covered[i] = 1;
    });
    var re = t.csRe;
    re.lastIndex = 0;
    while ((m = re.exec(clean))) {
      s = m.index + m[1].length; e = s + m[2].length;
      var over = false;
      for (var j = s; j < e; j++) if (covered[j]) { over = true; break; }
      if (over) continue;
      var info = t.csMap[m[2].replace(/\s+/g, ' ')];
      if (!info) continue;
      ent = t.list[info.id];
      if (ent.nx && ent.nx.test(clean.slice(e, e + 16))) continue;
      hits.push({ id: info.id, s: s, e: e, amb: info.amb });
    }
    var byLine = {};
    hits.forEach(function (h) {
      h.line = lineOf(starts, h.s);
      h.sec = sectionOf ? sectionOf(h.line) : null;
      (byLine[h.line] = byLine[h.line] || []).push(h);
    });
    // Everyday words ("Go", "Spark") count only next to other skills.
    var kept = hits.filter(function (h) {
      if (!h.amb) return true;
      if (h.sec === 'skills') return true;
      var cc = t.list[h.id].cc, mates = byLine[h.line], ambOther = false;
      for (var i = 0; i < mates.length; i++) {
        var o = mates[i];
        if (o.id === h.id || cc.indexOf(t.list[o.id].cat) < 0) continue;
        if (!o.amb) return true;
        ambOther = true;
      }
      return ambOther;
    });
    kept.sort(function (a, b) { return a.s - b.s; });
    return { hits: kept, clean: clean, starts: starts };
  }

  // ---------------------------------------------------------------- stemming and keywords
  function stem(w) {
    w = w.toLowerCase();
    if (w.length <= 3) return w;
    var o = w;
    if (/i[sz]ations?$/.test(w)) w = w.replace(/i[sz]ations?$/, 'iz');
    else if (/ations?$/.test(w) && w.length > 6) w = w.replace(/ations?$/, 'at');
    else if (/ments?$/.test(w) && w.length > 6) w = w.replace(/ments?$/, '');
    else if (/ies$/.test(w) && w.length > 4) w = w.replace(/ies$/, 'y');
    else if (/ing$/.test(w) && w.length > 5) w = w.replace(/ing$/, '');
    else if (/ed$/.test(w) && w.length > 4) w = w.replace(/ed$/, '');
    else if (/[^siu]s$/.test(w) && w.length > 3) w = w.replace(/s$/, '');
    if (w !== o && /([b-df-hj-np-tv-z])\1$/.test(w) && w.length <= 5 && !/(ss|ll|zz)$/.test(w)) w = w.slice(0, -1);
    if (/[^e]e$/.test(w) && w.length > 3) w = w.slice(0, -1);
    return w;
  }

  var STOP = toSet('a about above after again against all also am an and any are as at be because been before being below between both but by can could did do does doing down during each either else etc even ever every few for from further get got had has have having he her here hers herself him himself his how however i if in into is it its itself just let like may me might more most much must my myself no nor not now of off on once only or other ought our ours ourselves out over own per same shall she should so some such than that the their theirs them themselves then there these they this those through thus to too under until up upon us very via was we were what when where whether which while who whom whose why will with within without would yet you your yours yourself yourselves');
  var GENERIC = toSet([
    'ability abilities able accurate accuracy across additional advantage all-round amazing apply applicant applicants application applications',
    'approach appropriate areas around asap atleast attention attitude available awesome background based basic batch benefit benefits best better bonus',
    'build building candidate candidates capable career careers category ctc check client clients collaborate collaborating collaboration colleague colleagues company',
    'companys competitive complete comprehensive contact contract core create creating creative critical culture current customer customers daily day days',
    'deep degree deliver delivering demonstrated department description design designing desired detail details develop developing development different',
    'diversity driven drive driving duties dynamic eager effective effectively efficient efficiently eg eligible eligibility email employee employees employer',
    'employment end ensure ensuring entry environment equal equivalent essential etc excellent excited exciting existing experience experienced expert expertise',
    'exposure familiar familiarity fast field following fresher freshers full fulltime function functional future gender general given global goal goals good',
    'graduate graduates graduation great grow growing growth guidance help helping high highly hire hiring hours hybrid ideal ie immediate immediately impact',
    'implement implementing improve improving include includes including individual individuals industry information innovative inr insurance interest',
    'interested interview involve job jobs join joining junior key knowledge lakh lakhs large latest lead leading learn learning least level levels like',
    'location looking lpa maintain maintaining make making manage managing maximum member members mid minimum mission month monthly months motivated multiple',
    'need needed needs new next notice offer offers office onsite openings opportunities opportunity organisation organization others overall overview package',
    'paced paid part passion passionate people perks person plus position positions preferably preferred prior process processes product products professional',
    'professionals proficiency proficient profile proven provide providing qualification qualifications qualified quality range rate ready real recruiter',
    'related relevant remote reporting require required requirement requirements resource resources responsibilities responsibility responsible result results',
    'resume role roles salary seeking self senior service services set share similar skill skilled skills solid solution solutions specific stakeholders',
    'standard start strong success successful successfully summary support supporting take taking talent targets task tasks team teams technical technologies',
    'technology time times title today tools top track training type understand understanding urgent urgently use used using value values variety various',
    'vision want way ways week weekly well wide will work worked working works world year yearly years yrs bangalore bengaluru mumbai pune hyderabad chennai',
    'delhi noida gurgaon gurugram kolkata ahmedabad india indian remote-first wfh pvt ltd limited inc llp company\'s jd vacancy vacancies walk walkin',
    'whatsapp apply candidate\'s lacs crore annum stipend internship intern interns trainee trainees immediate joiners joiner',
    'clear simple language written verbal oral spoken field similar count pull turn run write present grasp data online firm',
    'handle handling closely close regular regularly key-skills strong-willed ensure enable enabling meet meeting meets per',
    'eg. e.g i.e within across along over under shift shifts weekend weekends saturday sunday monday friday male female',
    'nadu pradesh bengal kerala karnataka maharashtra gujarat rajasthan punjab haryana telangana andhra odisha bihar assam',
    'goa jharkhand chhattisgarh uttarakhand himachal jammu kashmir ncr jaipur lucknow indore bhopal nagpur surat vadodara',
    'coimbatore kochi cochin trivandrum thiruvananthapuram mysore mysuru mangalore mangaluru visakhapatnam vizag vijayawada',
    'patna ranchi bhubaneswar guwahati chandigarh mohali dehradun nashik aurangabad madurai trichy salem hubli belgaum thane',
    'navi faridabad ghaziabad kanpur agra varanasi raipur secunderabad calicut kozhikode thrissur pondicherry puducherry',
    'ludhiana amritsar jodhpur udaipur gwalior jabalpur rajkot gandhinagar new old city cities state states pan location-',
    'related plus-point tested valid'
  ].join(' '));
  function toSet(s) { var o = {}; s.split(/\s+/).forEach(function (w) { if (w) o[w] = 1; }); return o; }
  function skipWord(w) {
    return STOP[w] || GENERIC[w] || w.length < 3 || /^\d/.test(w) || (/s$/.test(w) && GENERIC[w.slice(0, -1)]);
  }

  // Splits text into phrases (runs of words with no punctuation between) of lowercase tokens.
  function phrases(text) {
    var out = [];
    text.toLowerCase().split(/[^a-z0-9'\s-]+|\n|\s-\s/).forEach(function (chunk) {
      var toks = (chunk.match(/[a-z][a-z0-9]*(?:'[a-z]+)?/g) || []).map(function (x) { return x.replace(/'s$/, ''); });
      if (toks.length) out.push(toks);
    });
    return out;
  }

  // ---------------------------------------------------------------- dates and experience
  var MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };
  var MON = '(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)';
  var DATE = '(?:' + MON + "\\.?,?\\s*'?\\s*(?:\\d{4}|\\d{2})\\b|\\d{1,2}\\s*[/.]\\s*(?:\\d{4}|\\d{2})\\b|(?:19|20)\\d{2}\\b)";
  var NOW = '(?:present|current(?:ly)?|now|till\\s+date|till\\s+now|to\\s+date|ongoing|today)';
  var RANGE = '(' + DATE + ')\\s*(?:-|to|till|until)\\s*(' + DATE + '|' + NOW + ')';
  // Dates are not results: "Jun 2024" or "2021" do not make a bullet quantified, but "2000 students" does.
  var DATE_ANY_RE = new RegExp('\\b' + MON + "\\.?,?\\s*'?\\s*(?:\\d{4}|\\d{2})\\b|\\b(?:19|20)\\d{2}\\b(?!\\s*[a-z%+])|\\b\\d{1,2}\\s*[/.]\\s*(?:19|20)?\\d{2}\\b", 'gi');
  var NOW_RE = new RegExp('^' + NOW + '$', 'i');

  function parseDate(s, isEnd, today) {
    s = s.toLowerCase().trim();
    if (NOW_RE.test(s)) return { y: today.getFullYear(), m: today.getMonth() + 1 };
    var y = s.match(/(\d{4}|\d{2})\s*$/);
    if (!y) return null;
    var year = parseInt(y[1], 10);
    if (y[1].length === 2) year += year <= (today.getFullYear() % 100) + 1 ? 2000 : 1900;
    var mm = s.match(/^([a-z]{3})/), num = s.match(/^(\d{1,2})\s*[/.]/), month = null;
    if (mm) month = MONTHS[mm[1]];
    else if (num) month = parseInt(num[1], 10);
    var yearOnly = !month;
    if (!month || month < 1 || month > 12) month = 1;
    return { y: year, m: month, yearOnly: yearOnly };
  }

  // Months covered by date ranges in the given lines, overlaps merged.
  // A line with no range but a stated length ("Intern, 2 months") adds that length.
  function monthsFromRanges(lines, today) {
    var spans = [], extra = 0, re = new RegExp(RANGE, 'gi'), nowIdx = today.getFullYear() * 12 + today.getMonth();
    lines.forEach(function (ln) {
      var m;
      if (!hasDateRange(ln)) {
        var d = ln.match(/\b(\d{1,2})\s*(?:months?|mos?)\b(?!\s+(?:of\s+)?(?:training|course|program))/i);
        if (d && +d[1] > 0) extra += Math.min(24, +d[1]);
        return;
      }
      re.lastIndex = 0;
      while ((m = re.exec(ln))) {
        var a = parseDate(m[1], false, today), b = parseDate(m[2], true, today);
        if (!a || !b) continue;
        var s = a.y * 12 + a.m - 1, e = b.y * 12 + b.m - 1;
        if (a.yearOnly && b.yearOnly) e = s + Math.max(3, (b.y - a.y) * 12) - 1;
        if (e > nowIdx) e = nowIdx;
        if (s > e || s > nowIdx || e - s > 600) continue;
        spans.push([s, e]);
      }
    });
    if (!spans.length) return extra ? extra : null;
    spans.sort(function (p, q) { return p[0] - q[0]; });
    var total = 0, cs = spans[0][0], ce = spans[0][1];
    for (var i = 1; i < spans.length; i++) {
      if (spans[i][0] <= ce + 1) ce = Math.max(ce, spans[i][1]);
      else { total += ce - cs + 1; cs = spans[i][0]; ce = spans[i][1]; }
    }
    return total + ce - cs + 1 + extra;
  }

  function hasDateRange(s) { return new RegExp(RANGE, 'i').test(s); }

  // ---------------------------------------------------------------- resume structure
  var HEADS = {
    summary: ['summary', 'professional summary', 'profile', 'profile summary', 'about me', 'about', 'objective', 'career objective', 'professional profile', 'personal statement', 'career summary', 'executive summary', 'overview'],
    experience: ['experience', 'work experience', 'professional experience', 'employment', 'employment history', 'work history', 'internship', 'internships', 'internship experience', 'experience and internships', 'work experience and internships', 'relevant experience', 'industrial experience', 'industry experience', 'professional background', 'career history', 'industrial training', 'training and internships'],
    projects: ['projects', 'project', 'academic projects', 'personal projects', 'key projects', 'project work', 'major projects', 'minor projects', 'projects undertaken', 'technical projects', 'selected projects', 'project experience', 'academic project', 'final year project', 'capstone project', 'research', 'research experience', 'publications'],
    skills: ['skills', 'technical skills', 'key skills', 'core skills', 'core competencies', 'competencies', 'skill set', 'skillset', 'skills and tools', 'tools', 'tools and technologies', 'technologies', 'tech stack', 'technical proficiency', 'it skills', 'computer skills', 'software skills', 'areas of expertise', 'expertise', 'skills summary', 'soft skills', 'technical expertise', 'programming languages', 'languages and tools', 'skills and abilities', 'skills and interests', 'strengths', 'key strengths'],
    education: ['education', 'educational qualification', 'educational qualifications', 'academic qualification', 'academic qualifications', 'academics', 'academic background', 'academic details', 'qualifications', 'educational background', 'education and training', 'academic profile'],
    certifications: ['certifications', 'certification', 'certificates', 'courses', 'licenses and certifications', 'trainings', 'training', 'online courses', 'certifications and courses', 'courses and certifications', 'training and certifications'],
    achievements: ['achievements', 'awards', 'honors', 'honours', 'accomplishments', 'awards and achievements', 'achievements and awards', 'scholastic achievements', 'academic achievements', 'extracurricular activities', 'extra curricular activities', 'co curricular activities', 'positions of responsibility', 'position of responsibility', 'leadership experience', 'leadership roles', 'volunteering', 'volunteer experience', 'activities', 'hackathons'],
    personal: ['personal details', 'personal information', 'personal profile', 'personal data', 'personal info'],
    declaration: ['declaration'],
    hobbies: ['hobbies', 'interests', 'hobbies and interests'],
    languages: ['languages', 'languages known', 'language proficiency']
  };
  var HEAD_MAP = {}, HEAD_TIGHT = {};
  function normHead(s) { return s.toLowerCase().replace(/&/g, ' and ').replace(/[^a-z]+/g, ' ').trim(); }
  Object.keys(HEADS).forEach(function (sec) {
    HEADS[sec].forEach(function (p) { var k = normHead(p); HEAD_MAP[k] = sec; HEAD_TIGHT[k.replace(/ /g, '')] = sec; });
  });

  function headingOf(line) {
    var s = line.trim().replace(/^(?:[\u2022*#>-]|\d{1,2}[.)])\s*/, '');
    if (!s) return null;
    var c = s.match(/^([^:]{2,45}):\s*(\S.*)$/);
    if (c && HEAD_MAP[normHead(c[1])]) return { sec: HEAD_MAP[normHead(c[1])], inline: true };
    if (s.length > 50) return null;
    s = s.replace(/[:|-]+$/, '').trim();
    if (/^(?:[A-Za-z] )+[A-Za-z]$/.test(s)) return HEAD_TIGHT[s.replace(/ /g, '').toLowerCase()] ? { sec: HEAD_TIGHT[s.replace(/ /g, '').toLowerCase()], inline: false } : null;
    var k = normHead(s);
    return HEAD_MAP[k] ? { sec: HEAD_MAP[k], inline: false } : null;
  }

  function looksLikeTitle(s) {
    var w = words(s);
    if (hasDateRange(s) && w <= 16) return true;
    if (w <= 7 && !/[.!?]$/.test(s)) {
      var caps = (s.match(/(?:^|\s)[A-Z][A-Za-z.&]*/g) || []).length;
      if (caps >= Math.ceil(w * 0.6)) return true;
    }
    return false;
  }

  function parseResume(raw) {
    var text = normalize(raw);
    var clean = maskNoise(text);
    var lines = clean.split('\n');
    var sec = [], heads = {}, found = {}, cur = 'header';
    lines.forEach(function (ln, i) {
      var h = headingOf(ln);
      if (h) { cur = h.sec; found[cur] = true; if (!h.inline) heads[i] = true; }
      sec[i] = cur;
    });
    var hasSections = !!(found.experience || found.projects || found.skills || found.education);
    var BODY = { experience: 1, projects: 1, achievements: 1 };
    var bullets = [], b = null;
    lines.forEach(function (ln, i) {
      var body = ln.replace(/^(?:[\u2022*-]|\d{1,2}[.)])\s+/, '').trim();
      var inBody = hasSections ? BODY[sec[i]] : i > 2;
      if (!inBody || !body || heads[i]) { b = null; return; }
      var isBullet = /^(?:[\u2022*-]|\d{1,2}[.)])\s+/.test(ln);
      if (!isBullet && b && /^[a-z(&,;]/.test(body)) { b.text += ' ' + body; return; }
      b = { text: body, line: i, sec: sec[i], marked: isBullet };
      bullets.push(b);
    });
    bullets = bullets.filter(function (x) { return words(x.text) >= 5 && !looksLikeTitle(x.text); });
    return {
      text: text, clean: clean, lines: lines, sec: sec, heads: heads, found: found,
      hasSections: hasSections, bullets: bullets, words: words(text)
    };
  }

  // ---------------------------------------------------------------- job description model
  var JD_REQ_HEAD = /^(?:requirements?|qualifications?|minimum qualifications?|basic qualifications?|required (?:skills|qualifications|experience)|must[\s-]haves?(?: skills)?|what you(?:'ll| will)? need|what we(?:'re| are) looking for|who you are|skills required|key skills|desired candidate profile|preferred candidate profile|candidate profile|eligibility(?: criteria)?|essential (?:skills|criteria)|mandatory skills|technical skills|skills (?:and|&) (?:experience|qualifications)|your profile|about you|you have|you bring|you should have|job requirements|skill ?set|skills|requirements and skills|education)\b/i;
  var JD_PREF_HEAD = /^(?:preferred (?:qualifications|skills|experience)|nice[\s-]to[\s-]haves?|good[\s-]to[\s-]haves?|bonus(?: points)?|pluses|plus points|added advantage|desirable(?: skills)?|optional|extra credit)\b/i;
  var JD_INFO_HEAD = /^(?:about (?:us|the company|company|[A-Z][\w&. ]+)|who we are|our story|company overview|perks|benefits|what we offer|why join us|why work with us|compensation|salary|location|how to apply|equal opportunity)\b/i;
  var JD_NEUTRAL_HEAD = /^(?:responsibilities|key responsibilities|roles? (?:and|&) responsibilities|what you(?:'ll| will) do|job description|about the role|the role|role overview|your role|day[\s-]to[\s-]day|job summary|role summary|duties)\b/i;
  var PREF_INLINE = /\b(?:nice[\s-]to[\s-]have|good[\s-]to[\s-]have|preferred|preferably|(?:is|are|would be) a plus|a plus|added advantage|an advantage|bonus|desirable|optional|not mandatory|not required)\b/i;
  var REQ_INLINE = /\b(?:must|mandatory|required|essential|strong (?:knowledge|experience|understanding|proficiency|command|skills)|proficient|proficiency|expertise in|hands[\s-]on)\b/i;
  var LEVEL_W = { required: 1, neutral: 0.8, preferred: 0.5, info: 0.35 };

  function jdHeading(line) {
    var s = line.trim().replace(/^(?:[\u2022*#>-]|\d{1,2}[.)])\s*/, '');
    if (!s || s.length > 70) return null;
    var inline = /:\s*\S/.test(s) && s.indexOf(':') < 50;
    var head = inline ? s.slice(0, s.indexOf(':')) : s.replace(/[:\s]+$/, '');
    if (!inline && !/:\s*$/.test(s) && words(s) > 7) return null;
    if (JD_PREF_HEAD.test(head)) return { level: 'preferred', inline: inline };
    if (JD_INFO_HEAD.test(head) && !/\b(?:role|job|position|you)\b/i.test(head)) return { level: 'info', inline: inline };
    if (JD_NEUTRAL_HEAD.test(head)) return { level: 'neutral', inline: inline };
    if (JD_REQ_HEAD.test(head)) return { level: 'required', inline: inline };
    return null;
  }

  function prepareJD(raw, today) {
    today = today || new Date();
    var text = normalize(raw);
    var clean = maskNoise(text);
    var lines = clean.split('\n');
    var lvl = [], cur = 'neutral', headLine = {};
    lines.forEach(function (ln, i) {
      var h = jdHeading(ln);
      if (h) { cur = h.level; if (!h.inline) { headLine[i] = true; lvl[i] = cur; return; } }
      var l = cur;
      if (cur !== 'info') {
        if (PREF_INLINE.test(ln)) l = 'preferred';
        else if (REQ_INLINE.test(ln)) l = 'required';
      }
      lvl[i] = l;
    });
    var titleLine = -1;
    for (var i = 0; i < lines.length; i++) if (lines[i].trim()) { if (words(lines[i]) <= 10) titleLine = i; break; }

    var t = taxonomy();
    var found = findSkills(text, null);
    var hits = found.hits;
    // Group mentions into requirement items; "A or B" lists become one item.
    var itemsByKey = {}, items = [];
    var lineHits = {};
    hits.forEach(function (h) { (lineHits[h.line] = lineHits[h.line] || []).push(h); });
    Object.keys(lineHits).forEach(function (ln) {
      var hs = lineHits[ln], li = +ln, groups = [], run = [hs[0]], ors = false;
      for (var k = 1; k < hs.length; k++) {
        var gap = found.clean.slice(hs[k - 1].e, hs[k].s);
        var a = t.list[hs[k - 1].id], b = t.list[hs[k].id];
        var isOr = /^\s*,?\s*(?:or|and\/or)\s*$/i.test(gap) || (/^\s*\/\s*$/.test(gap) && (a.rel.indexOf(b.id) >= 0 || a.cat === b.cat && a.cat !== 'lang'));
        var isList = /^\s*[,|]?\s*$/.test(gap) || /^\s*,?\s*and\s*$/i.test(gap) || /^\s*\/\s*$/.test(gap);
        if (isOr) { run.push(hs[k]); ors = true; continue; }
        if (isList && !ors) { run.push(hs[k]); continue; }
        flush(); run = [hs[k]]; ors = false;
      }
      flush();
      function flush() {
        if (!ors) { run.forEach(function (h) { groups.push([h]); }); return; }
        // In "A, B or C" keep the comma part together only if they are substitutes.
        var orStart = 0;
        for (var z = run.length - 1; z > 0; z--) {
          var g2 = found.clean.slice(run[z - 1].e, run[z].s);
          var or2 = /^\s*,?\s*(?:or|and\/or)\s*$/i.test(g2) || /^\s*\/\s*$/.test(g2);
          var same = t.list[run[z - 1].id].rel.indexOf(run[z].id) >= 0 || t.list[run[z - 1].id].cat === t.list[run[z].id].cat;
          if (!(or2 || same)) { orStart = z; break; }
        }
        run.slice(0, orStart).forEach(function (h) { groups.push([h]); });
        groups.push(run.slice(orStart));
      }
      groups.forEach(function (g) {
        var order = uniq(g.map(function (h) { return h.id; }));
        var ids = order.slice().sort(function (p, q) { return p - q; });
        var k2 = ids.join('|'), level = lvl[li] || 'neutral';
        var it = itemsByKey[k2];
        if (!it) { it = itemsByKey[k2] = { ids: ids, order: order, count: 0, level: level, title: false, first: g[0].s }; items.push(it); }
        it.count++;
        if (LEVEL_W[level] > LEVEL_W[it.level]) it.level = level;
        if (li === titleLine) it.title = true;
      });
    });
    // "Power BI or Tableau" stays an item of its own even when Power BI is also named alone:
    // the requirement accepts either, while the solo mention shows which one the team uses.
    items.forEach(function (it) {
      var w = 0;
      it.ids.forEach(function (id) { w = Math.max(w, t.list[id].w); });
      it.weight = w * LEVEL_W[it.level] * (1 + 0.15 * Math.min(it.count - 1, 3)) * (it.title ? 1.25 : 1);
      it.label = it.order.map(function (id) { return t.list[id].name; }).join(' or ');
      it.cat = t.list[it.order[0]].cat;
    });
    items.sort(function (a, b) { return b.weight - a.weight || a.first - b.first; });

    var firstHead = lines.length;
    for (var fh = 0; fh < lines.length; fh++) if (jdHeading(lines[fh])) { firstHead = fh; break; }
    var pn = properNouns(found.clean.split('\n'), titleLine, firstHead);
    var keywords = jdKeywords(found, lines, lvl, titleLine, pn.words, pn.meta);
    var req = jdRequirements(lines, lvl, titleLine);
    var cats = {};
    items.forEach(function (it) { cats[it.cat] = (cats[it.cat] || 0) + 1; });
    var techCount = 0;
    TECH.forEach(function (c) { techCount += cats[c] || 0; });
    var track = techCount >= 3 ? 'tech' : (cats.design || 0) >= 2 ? 'design' : 'general';
    var shingles = shingleSet(tokenLines(found.clean, found.hits));
    return {
      text: text, clean: clean, lines: lines, levels: lvl, items: items, keywords: keywords, req: req,
      track: track, words: words(text), title: titleLine >= 0 ? lines[titleLine].trim() : '', shingles: shingles, _jd: true
    };
  }

  // Names of companies, places and products are not keywords to copy into a resume.
  // A word counts as a name if it never appears in lower case and either appears
  // capitalised mid-sentence or sits on a company/header line.
  function properNouns(lines, titleLine, firstHead) {
    var lower = {}, cap = {}, meta = {}, metaLines = {};
    lines.forEach(function (ln, i) {
      if (i === titleLine) return;
      var isMeta = /\b(?:pvt|private|ltd|limited|inc|llp|llc|corp|corporation|gmbh|plc)\b/i.test(ln) || (i < firstHead && words(ln) <= 12);
      if (isMeta) metaLines[i] = 1;
      var m, re = /[A-Za-z][A-Za-z0-9']*/g;
      while ((m = re.exec(ln))) {
        var w = m[0], k = w.toLowerCase().replace(/'s$/, '');
        if (w === k) { lower[k] = 1; continue; }
        if (!/^[A-Z][a-z]/.test(w)) continue;           // ALL CAPS acronyms can be real keywords
        if (isMeta) { meta[k] = 1; continue; }
        var before = ln.slice(0, m.index).replace(/[\s\u2022*\-()"']+$/, '');
        if (before && !/[.!?:;|]$/.test(before)) cap[k] = 1;
      }
    });
    var out = {};
    Object.keys(cap).concat(Object.keys(meta)).forEach(function (k) { if (!lower[k]) out[k] = 1; });
    return { words: out, meta: metaLines };
  }

  function jdKeywords(found, lines, lvl, titleLine, proper, metaLines) {
    // Hide skill mentions so keywords are the other important words.
    var masked = found.clean.split('');
    found.hits.forEach(function (h) { for (var i = h.s; i < h.e; i++) masked[i] = '|'; });
    var mText = masked.join('');
    EDU.forEach(function (row) { mText = mText.replace(row[2], function (m) { return m.replace(/[^\n]/g, '|'); }); });
    var mLines = mText.split('\n');
    var cand = {}, order = 0, content = 0;
    mLines.forEach(function (ln, i) {
      if (metaLines[i]) return;
      var lw = LEVEL_W[lvl[i] || 'neutral'] * (i === titleLine ? 1.3 : 1);
      var bullet = /^\s*(?:\u2022|[*-]|\d{1,2}[.)])\s*/.test(ln);
      phrases(ln).forEach(function (toks, pi) {
        for (var k = 0; k < toks.length; k++) {
          var w = toks[k];
          if (skipWord(w) || proper[w]) continue;
          var opener = bullet && pi === 0 && k === 0;     // "Write ...", "Analyse ...": instructions, not keywords
          content++;
          add(stem(w), w, opener ? lw * 0.5 : lw);
          var n = toks[k + 1];
          if (!opener && n && !skipWord(n) && !proper[n]) add(stem(w) + ' ' + stem(n), w + ' ' + n, lw * 1.2);
        }
      });
    });
    function add(k, surface, w) {
      var c = cand[k];
      if (!c) c = cand[k] = { key: k, term: surface, score: 0, n: 0, first: order++, bigram: k.indexOf(' ') > 0 };
      c.score += w; c.n++;
    }
    var list = Object.keys(cand).map(function (k) { return cand[k]; });
    // A word pair seen once is usually noise. A term must be asked for at least
    // once in the requirements, or twice elsewhere, or sit in the job title.
    list = list.filter(function (c) { return (!c.bigram || c.n >= 2) && c.score >= 0.95; });
    list.sort(function (a, b) { return b.score - a.score || a.first - b.first; });
    var want = clamp(round(content / 14), 3, 12), picked = [];
    for (var i = 0; i < list.length && picked.length < want; i++) {
      var c = list[i];
      if (c.bigram) {
        var parts = c.key.split(' ');
        var both = picked.filter(function (p) { return !p.bigram && (p.key === parts[0] || p.key === parts[1]); }).length === 2;
        if (both) continue;
      } else if (picked.some(function (p) { return p.bigram && p.key.split(' ').indexOf(c.key) >= 0; })) continue;
      picked.push(c);
    }
    return picked.map(function (c) { return { key: c.key, term: c.term, weight: c.score, bigram: c.bigram }; });
  }

  var EDU = [
    [4, 'PhD', /\b(?:ph\.?\s?d|doctorate|doctoral)\b/gi],
    [3, "Master's", /\b(?:master'?s?|m\.?\s?tech|m\.\s?e\.|m\.?\s?sc|mca|mba|pgdm|pgdba|m\.\s?com|mcom|ms\s+in|post[\s-]?graduat\w*|m\.\s?a\.)(?![a-z])/gi],
    [2, "Bachelor's", /\b(?:bachelor'?s?|b\.?\s?tech|b\.\s?e\.?|b\.?\s?sc|bca|bba|bbm|b\.?\s?com|bcom|b\.?\s?pharm|mbbs|bds|llb|b\.\s?a\.|b\.?\s?arch|b\.?\s?des|undergraduate|graduat(?:e|es|ion)|any\s+degree)(?![a-z])/gi],
    [1, 'Diploma', /\bdiploma\b/gi],
    [0.5, '12th pass', /\b(?:12th|hsc|higher\s+secondary|10\s?\+\s?2|puc|senior\s+secondary)(?![a-z])/gi]
  ];
  function eduLevels(text) {
    var t = text, levels = [];
    EDU.forEach(function (row) {
      t = t.replace(row[2], function (m) { levels.push(row[0]); return blank(m); });
    });
    return levels;
  }
  function eduName(level) { for (var i = 0; i < EDU.length; i++) if (EDU[i][0] === level) return EDU[i][1]; return ''; }

  var YEAR_RES = [
    /(\d{1,2})\s*(?:\+|plus)?\s*(?:-|to)\s*\d{1,2}\s*\+?\s*(?:years?|yrs?)/gi,
    /(\d{1,2})\s*(?:\+|plus)\s*(?:years?|yrs?)/gi,
    /(?:minimum|min\.?|at\s+least|atleast|over|more\s+than)\s+(?:of\s+)?(\d{1,2})\s*(?:years?|yrs?)/gi,
    /(\d{1,2})\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant\s+|professional\s+|work\s+|industry\s+|hands[\s-]on\s+|proven\s+)?(?:experience|exp\b)/gi
  ];
  function jdRequirements(lines, lvl, titleLine) {
    var yrs = [], fresher = false, eduReq = [], eduPref = [];
    lines.forEach(function (ln, i) {
      var level = lvl[i] || 'neutral';
      if (level === 'info' || /\b(?:we|our|us)\b/i.test(ln)) return;
      if (/\bfreshers?\b|\bentry[\s-]level\b|\bno\s+(?:prior\s+)?experience\b/i.test(ln) &&
        !/freshers?\s+(?:need\s+not|should\s+not|cannot|can't|are\s+not|not)\b/i.test(ln)) fresher = true;
      // "1-3 years in digital marketing" counts too; ages, bonds and company history do not
      if (!/\bage[sd]?\b|\byears?\s+old\b|\bbond\b|\bbirth\b/i.test(ln)) {
        var s = ln;
        YEAR_RES.forEach(function (re) { s = s.replace(re, function (m, a) { yrs.push(+a); return ' '; }); });
      }
      var lv = eduLevels(ln);
      if (lv.length) (level === 'preferred' ? eduPref : eduReq).push(Math.min.apply(null, lv));
    });
    var years = yrs.length ? Math.min(25, Math.max.apply(null, yrs)) : null;
    if (fresher) years = 0;
    return {
      years: years,
      edu: eduReq.length ? Math.min.apply(null, eduReq) : null,
      eduPreferred: !eduReq.length && eduPref.length ? Math.min.apply(null, eduPref) : null
    };
  }

  // ---------------------------------------------------------------- copied text
  // Runs of 8 words shared with the job post, inside one line, ignoring punctuation.
  // Runs made mostly of skill names (a copied skills list) are not counted.
  var SH = 8;
  function tokenLines(clean, hits) {
    var mask = new Uint8Array(clean.length + 1), out = [], off = 0;
    hits.forEach(function (h) { for (var i = h.s; i < h.e; i++) mask[i] = 1; });
    clean.split('\n').forEach(function (ln) {
      var t = [], sk = [], m, re = /[A-Za-z0-9]+/g;
      while ((m = re.exec(ln))) { t.push(m[0].toLowerCase()); sk.push(mask[off + m.index]); }
      out.push({ t: t, s: sk });
      off += ln.length + 1;
    });
    return out;
  }
  function shingleSet(lines) {
    var set = {};
    lines.forEach(function (L) {
      for (var i = 0; i + SH <= L.t.length; i++) {
        var sk = 0;
        for (var j = i; j < i + SH; j++) sk += L.s[j];
        if (sk <= SH * 0.6) set[L.t.slice(i, i + SH).join(' ')] = 1;
      }
    });
    return set;
  }
  function copiedWords(lines, set) {
    var n = 0;
    lines.forEach(function (L) {
      var cov = new Uint8Array(L.t.length);
      for (var i = 0; i + SH <= L.t.length; i++) if (set[L.t.slice(i, i + SH).join(' ')]) for (var j = i; j < i + SH; j++) cov[j] = 1;
      for (var k = 0; k < cov.length; k++) n += cov[k];
    });
    return n;
  }

  // ---------------------------------------------------------------- resume checks
  var STRONG_VERBS = toSet('accelerated achieved acquired adapted addressed administered advised advocated analysed analyzed architected arranged assembled assessed audited authored automated balanced benchmarked boosted briefed budgeted built calculated campaigned captured catalogued championed clarified closed coached coded collaborated collected compiled completed composed computed conceived conceptualized conducted configured consolidated constructed consulted contributed converted coordinated corrected created cultivated curated customized cut debugged decreased defined delivered demonstrated deployed designed detected developed devised diagnosed directed discovered documented doubled drafted drove earned edited educated eliminated enabled engineered enhanced established evaluated executed expanded expedited experimented explored extracted facilitated finalized forecasted formulated founded generated grew guided halved headed identified implemented improved increased influenced initiated innovated inspected installed instituted instructed integrated interpreted interviewed introduced invented investigated launched led leveraged lifted maintained managed mapped marketed maximized measured mentored merged migrated minimized mobilized modeled modelled modernized monitored motivated negotiated onboarded operated optimized orchestrated organized originated outperformed overhauled oversaw owned partnered performed piloted pioneered planned predicted prepared presented prioritized processed produced programmed promoted proposed prototyped proved provided published raised ran rebuilt recommended reconciled recruited redesigned reduced refactored refined reorganized repaired replaced reported represented researched resolved restructured revamped reviewed revised saved scaled scheduled scoped scripted secured segmented served shipped simplified simulated solved sourced spearheaded standardized steered streamlined strengthened structured supervised surveyed sustained synthesized systematized tackled taught tested tracked trained transformed translated tripled troubleshot tuned turned uncovered unified upgraded validated verified visualized won wrote');
  var WEAK_START = /^(?:i\s+|we\s+)?(?:was\s+|were\s+)?(?:responsible\s+for|worked\s+(?:on|with|in)|working\s+on|helped|helping|assisted|assisting|involved\s+in|participated\s+in|duties\s+included|tasked\s+with|handled|did|got|tried)\b/i;
  var WEAK_ANY = [
    [/\bresponsible\s+for\b/i, 'responsible for'], [/\bworked\s+on\b/i, 'worked on'], [/\bhelped\b/i, 'helped'],
    [/\bassisted\s+(?:in|with)\b/i, 'assisted in'], [/\binvolved\s+in\b/i, 'involved in'], [/\bparticipated\s+in\b/i, 'participated in'],
    [/\bduties\s+included\b/i, 'duties included'], [/\btasked\s+with\b/i, 'tasked with'], [/\bvarious\b/i, 'various'], [/\betc\.?(?=\s|$)/i, 'etc.']
  ];
  var BUZZ = ['hardworking', 'hard-working', 'hard working', 'go-getter', 'synergy', 'team player', 'detail-oriented', 'detail oriented', 'self-motivated', 'self motivated', 'results-driven', 'result-oriented', 'results-oriented', 'dynamic', 'passionate', 'think outside the box', 'motivated', 'dedicated', 'enthusiastic', 'quick learner', 'fast learner', 'highly skilled', 'strategic thinker', 'go-to person', 'rockstar', 'ninja', 'guru', 'perfectionist', 'punctual', 'sincere', 'honest', 'goal-oriented', 'goal oriented'];
  var PERSONAL = [
    [/\b(?:date\s+of\s+birth|d\.\s?o\.\s?b\.?|dob)\b/i, 'date of birth'],
    [/\b(?:father|mother)'?s?\s+name\b/i, "parents' names"],
    [/\bmarital\s+status\b|\bunmarried\b/i, 'marital status'],
    [/\breligion\b|\bcaste\b/i, 'religion or caste'],
    [/\b(?:gender|sex)\s*:/i, 'gender'],
    [/\bnationality\b/i, 'nationality'],
    [/\bblood\s+group\b/i, 'blood group'],
    [/\b(?:passport|aadhaar|aadhar|pan)\s*(?:no\b|number|card)/i, 'ID numbers'],
    [/\b(?:height|weight)\s*:/i, 'height or weight'],
    [/\bhereby\s+declare\b|^declaration\b/im, 'a declaration']
  ];
  var GENERIC_OBJECTIVE = /\b(?:challenging\s+(?:environment|position|role|career|job|opportunity)|utili[sz]e\s+my\s+(?:skills|knowledge|abilities)|growth\s+of\s+the\s+(?:organi[sz]ation|company)|seeking\s+a\s+(?:challenging|suitable|good|responsible|reputed)|to\s+obtain\s+a\s+(?:position|job|role)|to\s+work\s+(?:in|with)\s+an?\s+(?:organi[sz]ation|company|environment|reputed)|mutual\s+growth|esteemed\s+organi[sz]ation|reputed\s+(?:organi[sz]ation|company|firm))\b/i;
  var EMAIL_ONE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;

  function findPhone(text) {
    var m, re = /\+?\d[\d\s().-]{8,18}\d/g;
    while ((m = re.exec(text))) {
      var d = m[0].replace(/\D/g, '');
      if (d.length >= 10 && d.length <= 13 && !/^(?:19|20)\d{2}(?:19|20)\d{2}$/.test(d)) return m[0];
    }
    return null;
  }

  function quantified(s) {
    var t = s.replace(DATE_ANY_RE, ' ');
    return /\d/.test(t) || /%|\u20B9|\$|\brs\.?\s|\blakhs?\b|\bcrores?\b|\bdoubled\b|\btripled\b|\bhalved\b/i.test(t);
  }

  function firstWord(s) { var m = s.toLowerCase().match(/^[a-z]+/); return m ? m[0] : ''; }

  function runChecks(r, jd, resumeSkillCount, copied) {
    var checks = [];
    function add(id, w, status, label, detail, items) { checks.push({ id: id, w: w, status: status, label: label, detail: detail, items: items || [] }); }
    var text = r.text;

    // Contact details
    var email = (text.match(EMAIL_ONE) || [null])[0], phone = findPhone(text);
    var linkedin = /linkedin\.com\/in\/|\blinkedin\b/i.test(text);
    var missing = [];
    if (!email) missing.push('email');
    if (!phone) missing.push('phone number');
    add('contact', 2, missing.length === 0 ? (linkedin ? 'pass' : 'warn') : 'fail', 'Contact details',
      missing.length ? 'Add your ' + missing.join(' and ') + ' at the top, as plain text.'
        : linkedin ? 'Email, phone and LinkedIn are easy to find.' : 'Email and phone found. Add your LinkedIn profile link too.');

    // Sections
    var f = r.found, need = [];
    if (!f.experience && !f.projects) need.push('Experience or Projects');
    if (!f.skills) need.push('Skills');
    if (!f.education) need.push('Education');
    add('sections', 2, !r.hasSections || (!f.experience && !f.projects) ? 'fail' : need.length ? 'warn' : 'pass', 'Clear sections',
      !r.hasSections ? 'No standard headings found. Use headings like Experience, Projects, Skills and Education so ATS software can read each part.'
        : need.length ? 'Add a ' + need.join(', ') + ' section with that exact heading.' : 'Experience/Projects, Skills and Education headings found.');

    // Length
    var w = r.words;
    add('length', 1, w < 150 ? 'fail' : w < 250 ? 'warn' : w > 950 ? 'warn' : 'pass', 'Length',
      w < 150 ? 'Only ' + w + ' words. Add projects, results and skills: most shortlisted resumes have 300 to 700 words.'
        : w < 250 ? w + ' words is on the thin side. Add one or two more project or internship bullets.'
          : w > 950 ? w + ' words is long. Cut older or less relevant points; one page is enough early in a career.'
            : w + ' words: a good length.');

    // Bullets: numbers, verbs, weak phrases
    var bl = r.bullets, n = bl.length;
    var q = bl.filter(function (b) { return quantified(b.text); });
    var strong = bl.filter(function (b) { return STRONG_VERBS[firstWord(b.text)]; });
    var weak = bl.filter(function (b) { return WEAK_START.test(b.text); });
    if (n === 0) {
      add('quantified', 3, 'fail', 'Results with numbers', 'No bullet points found under Experience or Projects. Describe each role or project in 2 to 4 bullets that start with a verb.');
    } else {
      var qp = q.length / n;
      add('quantified', 3, qp >= 0.4 ? 'pass' : qp >= 0.15 ? 'warn' : 'fail', 'Results with numbers',
        q.length + ' of ' + n + ' bullets show a number (users, %, \u20B9, time saved). Aim for at least half.',
        bl.filter(function (b) { return !quantified(b.text); }).slice(0, 3).map(function (b) { return b.text; }));
      var sp = strong.length / n;
      add('verbs', 2, sp >= 0.6 ? 'pass' : sp >= 0.3 ? 'warn' : 'fail', 'Strong action verbs',
        strong.length + ' of ' + n + ' bullets start with a strong verb like Built, Reduced or Led.',
        weak.slice(0, 3).map(function (b) { return b.text; }));
    }
    var weakFound = [];
    WEAK_ANY.forEach(function (p) { if (p[0].test(text)) weakFound.push(p[1]); });
    add('weak', 1.5, weakFound.length === 0 ? 'pass' : weakFound.length <= 2 ? 'warn' : 'fail', 'Weak phrases',
      weakFound.length ? 'Replace "' + weakFound.join('", "') + '" with what you did and what changed.' : 'No weak filler phrases found.', weakFound);

    // Repeated opening verbs
    var counts = {};
    bl.forEach(function (b) { var v = firstWord(b.text); if (v) counts[v] = (counts[v] || 0) + 1; });
    var reps = Object.keys(counts).filter(function (v) { return counts[v] >= 3; }).map(function (v) { return cap(v) + ' \u00D7' + counts[v]; });
    add('repeats', 0.5, reps.length ? 'warn' : 'pass', 'Varied wording',
      reps.length ? 'Several bullets start the same way (' + reps.join(', ') + '). Vary the verbs.' : 'Bullets start with varied verbs.');

    // Personal details (common in Indian resumes, not needed)
    var personal = [];
    PERSONAL.forEach(function (p) { if (p[0].test(text)) personal.push(p[1]); });
    add('personal', 1.5, personal.length === 0 ? 'pass' : personal.length <= 2 ? 'warn' : 'fail', 'No unneeded personal details',
      personal.length ? 'Remove ' + personal.join(', ') + '. Recruiters do not need them, they take space, and they can invite bias.' : 'No date of birth, family details or declaration. Good.', personal);

    // Objective
    var generic = GENERIC_OBJECTIVE.test(text);
    add('objective', 0.5, generic ? 'warn' : 'pass', 'Specific summary',
      generic ? 'Your objective is generic ("challenging environment", "growth of the organization"). Replace it with 2 lines: who you are, your top skills, and the role you want.' : 'No generic objective statement.');

    // First person
    var pron = 0;
    bl.forEach(function (b) { pron += (b.text.match(/\b(?:I|me|my|myself)\b/g) || []).length; });
    add('pronouns', 0.5, pron >= 2 ? 'warn' : 'pass', 'No "I" or "my" in bullets',
      pron >= 2 ? 'Bullets use "I" or "my" ' + pron + ' times. Start with the verb instead: "Built...", not "I built...".' : 'Bullets are written without "I" and "my".');

    // Buzzwords
    var low = text.toLowerCase(), buzz = BUZZ.filter(function (b) { return low.indexOf(b) >= 0; });
    add('buzzwords', 0.5, buzz.length >= 4 ? 'warn' : 'pass', 'Few buzzwords',
      buzz.length >= 4 ? 'Words like "' + buzz.slice(0, 4).join('", "') + '" say little. Show these qualities through results.' : 'Not overloaded with buzzwords.', buzz);

    // Dates on roles
    if (f.experience) {
      var expLines = r.lines.filter(function (ln, i) { return r.sec[i] === 'experience'; });
      var dated = expLines.some(hasDateRange);
      add('dates', 1, dated ? 'pass' : 'warn', 'Dates on each role',
        dated ? 'Roles have start and end dates.' : 'Add month and year ranges (for example Jun 2024 - Nov 2024) to each role.');
    }

    // Links that fit the role
    if (jd) {
      var hasCode = /github\.com|gitlab\.com|kaggle\.com|github\.io|vercel\.app|netlify\.app|\bportfolio\b/i.test(text);
      var hasDesign = /behance\.net|dribbble\.com|\bportfolio\b/i.test(text);
      if (jd.track === 'tech') add('links', 0.5, hasCode ? 'pass' : 'warn', 'Proof of work link', hasCode ? 'A GitHub, Kaggle or portfolio link is included.' : 'Add a GitHub, Kaggle or portfolio link so recruiters can see your work.');
      else if (jd.track === 'design') add('links', 0.5, hasDesign ? 'pass' : 'warn', 'Portfolio link', hasDesign ? 'A portfolio link is included.' : 'Add a Behance, Dribbble or portfolio link.');
      // Text copied from the job description
      add('copied', 2, copied >= 20 ? 'fail' : copied >= 10 ? 'warn' : 'pass', 'Written in your own words',
        copied >= 20 ? 'About ' + copied + ' words are copied word for word from the job post. Recruiters notice this; describe your own work in your own words.'
          : copied >= 10 ? 'A sentence or two matches the job post word for word. Rewrite it to describe what you did.'
            : 'No large chunks copied from the job description.');
    }
    if (resumeSkillCount === 0) checks.push({ id: 'noskills', w: 0, status: 'fail', label: 'Skills found', detail: 'No known skills were found. Check that the text pasted correctly.', items: [] });
    return checks;
  }

  // ---------------------------------------------------------------- bullet rewrites
  var IRREG_PAST = { running: 'ran', leading: 'led', building: 'built', writing: 'wrote', making: 'made', teaching: 'taught', selling: 'sold', buying: 'bought', driving: 'drove', giving: 'gave', taking: 'took', getting: 'got', keeping: 'kept', holding: 'held', setting: 'set', putting: 'put', meeting: 'met', finding: 'found', bringing: 'brought', thinking: 'thought', speaking: 'spoke', growing: 'grew', beginning: 'began', overseeing: 'oversaw', undertaking: 'undertook', sending: 'sent', spending: 'spent', winning: 'won', drawing: 'drew', choosing: 'chose', doing: 'did', seeing: 'saw', going: 'went', understanding: 'understood', paying: 'paid', cutting: 'cut', shipping: 'shipped', planning: 'planned', mapping: 'mapped', scanning: 'scanned', stopping: 'stopped', debugging: 'debugged', programming: 'programmed', controlling: 'controlled', modelling: 'modelled', labelling: 'labelled', travelling: 'travelled', submitting: 'submitted', committing: 'committed', referring: 'referred', transferring: 'transferred', logging: 'logged', tagging: 'tagged', chatting: 'chatted', running_: 'ran' };
  var IRREG_ING = { run: 'running', plan: 'planning', set: 'setting', get: 'getting', cut: 'cutting', win: 'winning', ship: 'shipping', map: 'mapping', stop: 'stopping', begin: 'beginning', put: 'putting', see: 'seeing', be: 'being', lie: 'lying', die: 'dying', tie: 'tying', log: 'logging', tag: 'tagging' };
  function pastOf(g) {
    g = g.toLowerCase();
    if (IRREG_PAST[g]) return IRREG_PAST[g];
    var b = g.replace(/ing$/, '');
    if (/[^aeiou]y$/.test(b)) return b.slice(0, -1) + 'ied';
    if (/e$/.test(b)) return b + 'd';
    return b + 'ed';
  }
  function ingOf(v) {
    v = v.toLowerCase();
    if (IRREG_ING[v]) return IRREG_ING[v];
    if (/ie$/.test(v)) return v.slice(0, -2) + 'ying';
    if (/[^aeiou]e$/.test(v) && !/ee$/.test(v)) return v.slice(0, -1) + 'ing';
    if (/ing$/.test(v)) return v;
    return v + 'ing';
  }
  var NOT_VERB = /^(?:the|a|an|our|my|their|his|her|its|in|with|to|on|for|team|teams|customers?|clients?|students?|users?|seniors?|colleagues|staff|management|senior|junior|company|organi[sz]ation|business|department|developers?|engineers?|manager|managers|lead|leads|faculty|professors?|people|marketing|sales|operations|hr|finance|product|design|data|it)$/i;
  // Placeholders in [brackets] tell the user what to fill in with real numbers.
  var HINTS = [
    [/\b(?:model|models|accuracy|predict\w*|classif\w*|detect\w*|recogni\w*)\b/i, ', reaching [X]% accuracy'],
    [/\b(?:delays?|late|turnaround|tat|waiting\s+time|delivery\s+time)\b/i, ', cutting delays by [X]%'],
    [/\b(?:automat\w*|scripts?|manual)\b/i, ', saving [N] hours a week'],
    [/\b(?:dashboards?|reports?|reporting)\b/i, ', saving [N] hours of manual work a week'],
    [/\b(?:speed|latency|load\s+time|performance|faster|optimi[sz]\w*)\b/i, ', cutting load time by [X]%'],
    [/\b(?:costs?|budgets?|spend|expenses?|savings?)\b/i, ', saving \u20B9[X] a month'],
    [/\b(?:events?|fest|meet|workshops?|webinars?|seminars?|camps?|drives?|hackathons?)\b/i, ', for [N] attendees'],
    [/\b(?:sales|revenue|profit|gmv|conversions?)\b(?!\s+(?:team|reports?|executives?|calls?|data|people|meet))/i, ', adding \u20B9[X] in revenue'],
    [/\b(?:complaints?|tickets?|queries|grievances?|escalations?)\b/i, ', resolving [N] a week'],
    [/\b(?:blogs?|posts?|articles?|newsletters?|videos?|reels?)\b/i, ', reaching [N] readers a month'],
    [/\b(?:campaigns?|social\s+media|seo|engagement|followers?)\b/i, ', lifting engagement by [X]%'],
    [/\b(?:bugs?|defects?|tests?|tested|testing|qa)\b/i, ', catching [N] defects before release'],
    [/\b(?:led|leading|mentored|managed|supervised|headed|coordinated)\b.*\b(?:team|interns?|volunteers?|staff|members|engineers|developers|people|juniors)\b/i, ' ([N] people)'],
    [/\b(?:data|dataset|datasets|records|rows)\b/i, ', covering [N] records'],
    [/\b(?:users?|customers?|clients?|students?|members?|subscribers?|visitors?|patients?|stores?)\b/i, ', covering [N] @'],
    [/\b(?:apps?|website|portal|apis?|platform|bot|extension|tool|software)\b/i, ', used by [N] users']
  ];
  function metricHint(s) {
    for (var i = 0; i < HINTS.length; i++) {
      var m = s.match(HINTS[i][0]);
      if (m) {
        var noun = m[0].toLowerCase();
        if (!/s$/.test(noun)) noun += 's';
        if (HINTS[i][1].indexOf('@') >= 0 && /\b(?:built|developed|launched|created|designed|shipped|app|website|platform|tool|portal|bot)\b/i.test(s)) return ', used by [N] ' + noun;
        return HINTS[i][1].replace('@', noun);
      }
    }
    return ' [add the result: a number, % or \u20B9 amount]';
  }

  function rewriteBullet(text) {
    var orig = text.replace(/^(?:[\u2022*-]|\d{1,2}[.)])\s*/, '').trim().replace(/[.;]+$/, '');
    var s = orig.replace(/^(?:i|we)\s+/i, ''), m, why = [];
    function rest() { return s.slice(m[0].length); }
    if ((m = s.match(/^(?:was\s+|were\s+)?responsible\s+for\s+([a-z]+ing)\b\s*/i))) s = pastOf(m[1]) + ' ' + rest();
    else if ((m = s.match(/^(?:was\s+|were\s+)?responsible\s+for\s+/i))) s = 'Owned ' + rest();
    else if ((m = s.match(/^(?:worked|working)\s+on\s+([a-z]+ing)\b\s*/i))) s = pastOf(m[1]) + ' ' + rest();
    else if ((m = s.match(/^(?:worked|working)\s+on\s+/i))) s = 'Contributed to ' + rest();
    else if ((m = s.match(/^(?:worked|working)\s+with\s+/i))) s = 'Partnered with ' + rest();
    else if ((m = s.match(/^(?:helped|helping)\s+(?:to\s+)?([a-z]+)\b/i))) {
      if (NOT_VERB.test(m[1])) s = 'Supported ' + s.replace(/^(?:helped|helping)\s+/i, '');
      else s = 'Contributed to ' + ingOf(m[1]) + rest();
    }
    else if ((m = s.match(/^(?:assisted|assisting)\s+(?:in|with)\s+([a-z]+ing)\b\s*/i))) s = pastOf(m[1]) + ' ' + rest();
    else if ((m = s.match(/^(?:assisted|assisting)\s+(?:in\s+|with\s+)?/i))) s = 'Supported ' + rest();
    else if ((m = s.match(/^(?:was\s+)?involved\s+in\s+([a-z]+ing)\b\s*/i))) s = pastOf(m[1]) + ' ' + rest();
    else if ((m = s.match(/^(?:was\s+)?(?:involved|participated)\s+in\s+/i))) s = 'Contributed to ' + rest();
    else if ((m = s.match(/^duties\s+included\s+([a-z]+ing)\b\s*/i))) s = pastOf(m[1]) + ' ' + rest();
    else if ((m = s.match(/^(?:handled|tasked\s+with)\s+/i))) s = 'Managed ' + rest();
    if (s !== orig) why.push('Starts with what you did');
    s = cap(s.trim().replace(/\s{2,}/g, ' '));
    if (!quantified(s)) { s += metricHint(s); why.push('Adds a number to fill in'); }
    if (s === orig) return null;
    return { before: orig, after: s, why: why };
  }

  // ---------------------------------------------------------------- analysis
  function analyze(resumeText, jdInput, opts) {
    opts = opts || {};
    var today = opts.today || new Date();
    var jd = jdInput && jdInput._jd ? jdInput : prepareJD(jdInput, today);
    var r = parseResume(resumeText);
    if (r.words < 30) return { error: 'resume-short', message: 'The resume text is too short. Paste the whole resume or upload the file.' };
    if (jd.words < 15) return { error: 'jd-short', message: 'The job description is too short. Paste the full posting, including requirements.' };
    var t = taxonomy();

    // Resume skills
    var rs = findSkills(r.text, function (li) { return r.sec[li]; });
    var direct = {}, secsOf = {};
    rs.hits.forEach(function (h) { direct[h.id] = (direct[h.id] || 0) + 1; (secsOf[h.id] = secsOf[h.id] || {})[h.sec || 'header'] = 1; });
    var evidenceSecs = r.found.experience || r.found.projects;
    var EVIDENCE = { experience: 1, projects: 1, achievements: 1, certifications: 1 };
    var shown = {};
    rs.hits.forEach(function (h) {
      if (!EVIDENCE[h.sec]) return;
      shown[h.id] = 1;
      t.list[h.id].proves.forEach(function (p) { shown[p] = 1; });
    });
    var listedOnly = {};
    Object.keys(direct).forEach(function (id) { if (evidenceSecs && !shown[id]) listedOnly[id] = 1; });
    var implied = {};
    Object.keys(direct).forEach(function (id) {
      t.list[id].proves.forEach(function (p) { if (!direct[p] && implied[p] == null) implied[p] = +id; });
    });
    function have(id) { return direct[id] || implied[id] != null; }

    // Skill items
    var items = jd.items.map(function (it) {
      var best = { credit: 0, status: 'missing', via: null, id: it.order[0] };
      it.order.forEach(function (id) {
        var c;
        if (direct[id]) c = listedOnly[id] ? { credit: 0.85, status: 'listed', via: null } : { credit: 1, status: 'matched', via: null };
        else if (implied[id] != null) c = { credit: 0.75, status: 'implied', via: t.list[implied[id]].name };
        else {
          var rel = t.list[id].rel.filter(have)[0];
          c = rel != null ? { credit: 0.4, status: 'related', via: t.list[rel].name } : { credit: 0, status: 'missing', via: null };
        }
        c.id = id;
        if (c.credit > best.credit) best = c;
      });
      return {
        label: it.label, names: it.order.map(function (id) { return t.list[id].name; }), skill: t.list[best.id].name,
        cat: it.cat, catLabel: CAT[it.cat][0], level: it.level, weight: it.weight,
        status: best.status, credit: best.credit, via: best.via
      };
    });
    var wSum = 0, wGot = 0;
    items.forEach(function (it) { wSum += it.weight; wGot += it.weight * it.credit; });
    var skillScore = items.length ? round(100 * wGot / wSum) : null;

    // Keywords
    var rStems = {}, rBi = {};
    phrases(r.text).forEach(function (toks) {
      for (var k = 0; k < toks.length; k++) {
        rStems[stem(toks[k])] = 1;
        if (toks[k + 1] && !skipWord(toks[k]) && !skipWord(toks[k + 1])) rBi[stem(toks[k]) + ' ' + stem(toks[k + 1])] = 1;
      }
    });
    var kw = jd.keywords.map(function (k) {
      var status;
      if (k.bigram) {
        var p = k.key.split(' ');
        status = rBi[k.key] ? 'matched' : rStems[p[0]] && rStems[p[1]] ? 'partial' : 'missing';
      } else status = rStems[k.key] ? 'matched' : 'missing';
      return { term: k.term, weight: k.weight, status: status, credit: status === 'matched' ? 1 : status === 'partial' ? 0.5 : 0 };
    });
    var kSum = 0, kGot = 0;
    kw.forEach(function (k) { kSum += k.weight; kGot += k.weight * k.credit; });
    var keywordScore = kw.length ? round(100 * kGot / kSum) : null;

    // Requirements
    var expLines = r.lines.filter(function (ln, i) { return r.sec[i] === 'experience'; });
    var months = r.found.experience ? monthsFromRanges(expLines, today) : null;
    var stated = r.text.match(/(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:[a-z]+\s+){0,3}?(?:experience|exp\b)/i);
    var foundYears = stated ? parseFloat(stated[1]) : months != null ? Math.round(months / 12 * 10) / 10 : null;
    var exp = null;
    if (jd.req.years != null) {
      var ok = jd.req.years === 0 || (foundYears != null && foundYears >= jd.req.years * 0.9);
      exp = {
        required: jd.req.years, found: foundYears, months: stated ? null : months, ok: ok,
        score: jd.req.years === 0 ? 100 : foundYears == null ? 60 : clamp(round(100 * foundYears / jd.req.years), 0, 100)
      };
    }
    var eduText = r.found.education ? r.lines.filter(function (ln, i) { return r.sec[i] === 'education'; }).join('\n') : r.text;
    var rEdu = eduLevels(eduText);
    var rLevel = rEdu.length ? Math.max.apply(null, rEdu) : null;
    var edu = null;
    if (jd.req.edu != null) {
      var eok = rLevel != null && rLevel >= jd.req.edu;
      edu = { required: eduName(jd.req.edu), found: rLevel != null ? eduName(rLevel) : null, ok: eok, score: rLevel == null ? 60 : eok ? 100 : 40 };
    }
    var reqParts = [];
    if (exp) reqParts.push([exp.score, 0.6]);
    if (edu) reqParts.push([edu.score, 0.4]);
    var reqScore = reqParts.length ? round(reqParts.reduce(function (a, p) { return a + p[0] * p[1]; }, 0) / reqParts.reduce(function (a, p) { return a + p[1]; }, 0)) : null;

    // Resume quality
    var checks = runChecks(r, jd, Object.keys(direct).length, copiedWords(tokenLines(rs.clean, rs.hits), jd.shingles));
    var qSum = 0, qGot = 0;
    checks.forEach(function (c) { qSum += c.w; qGot += c.w * (c.status === 'pass' ? 1 : c.status === 'warn' ? 0.5 : 0); });
    var qualityScore = qSum ? round(100 * qGot / qSum) : 0;

    // Overall
    var parts = [
      { id: 'skills', label: 'Skills match', score: skillScore, w: 0.5 * (items.length >= 4 ? 1 : items.length / 4) },
      { id: 'keywords', label: 'Keywords', score: keywordScore, w: 0.15 },
      { id: 'quality', label: 'Resume quality', score: qualityScore, w: 0.2 },
      { id: 'requirements', label: 'Experience and education', score: reqScore, w: 0.15 }
    ];
    var tw = 0, tot = 0;
    parts.forEach(function (p) { if (p.score != null && p.w > 0) { tw += p.w; tot += p.score * p.w; } });
    var score = tw ? round(tot / tw) : 0;
    var grade = score >= 80 ? 'Strong match' : score >= 65 ? 'Good match' : score >= 50 ? 'Fair match' : 'Low match';

    var resumeSkills = Object.keys(direct).map(function (id) { return t.list[id].name; });
    var jdNames = {};
    jd.items.forEach(function (it) { it.ids.forEach(function (id) { jdNames[id] = 1; }); });
    var extra = Object.keys(direct).filter(function (id) { return !jdNames[id] && t.list[id].cat !== 'soft' && t.list[id].cat !== 'human'; })
      .map(function (id) { return t.list[id].name; });

    var rewrites = [];
    r.bullets.forEach(function (b) {
      if (WEAK_START.test(b.text) || !quantified(b.text)) { var rw = rewriteBullet(b.text); if (rw) rewrites.push(rw); }
    });

    var report = {
      score: score, grade: grade, parts: parts.map(function (p) { return { id: p.id, label: p.label, score: p.score }; }),
      skills: items, keywords: kw, checks: checks,
      requirements: { experience: exp, education: edu },
      rewrites: rewrites, resumeSkills: resumeSkills, extraSkills: extra,
      jdTitle: jd.title, contact: { email: (r.text.match(EMAIL_ONE) || [null])[0], phone: findPhone(r.text) },
      stats: { words: r.words, bullets: r.bullets.length }
    };
    report.fixes = buildFixes(report);
    return report;
  }

  // Missing required skills, without repeating "Power BI" when "Power BI or Tableau" is also missing.
  function missingSkills(skills, withPreferred) {
    var miss = skills.filter(function (s) { return s.status === 'missing' && (withPreferred || (s.level !== 'preferred' && s.level !== 'info')); });
    var inOr = {};
    miss.forEach(function (s) { if (s.names.length > 1) s.names.forEach(function (n) { inOr[n] = 1; }); });
    return miss.filter(function (s) { return s.names.length > 1 || !inOr[s.names[0]]; }).map(function (s) { return s.label; });
  }

  function buildFixes(rep) {
    var fixes = [];
    function add(impact, title, detail, items) { fixes.push({ impact: impact, title: title, detail: detail, items: items || [] }); }
    var missReq = missingSkills(rep.skills, false);
    var missPref = rep.skills.filter(function (s) { return s.status === 'missing' && s.level === 'preferred'; });
    if (missReq.length) add(3, 'Add the missing skills you really have',
      'The job asks for these and your resume does not name them. If you have used them, write them into a project or job bullet, not only the skills list. If you have not, they are what to learn next.',
      missReq.slice(0, 6));
    var copied = rep.checks.filter(function (c) { return c.id === 'copied' && c.status === 'fail'; })[0];
    if (copied) add(3, 'Rewrite text copied from the job post', copied.detail);
    var contact = rep.checks.filter(function (c) { return c.id === 'contact' && c.status === 'fail'; })[0];
    if (contact) add(3, 'Fix your contact details', contact.detail);
    var q = rep.checks.filter(function (c) { return c.id === 'quantified' && c.status !== 'pass'; })[0];
    if (q) add(2.5, 'Put numbers in your bullets', q.detail + ' Use the suggested rewrites below.', q.items);
    var exp = rep.requirements.experience;
    if (exp && !exp.ok && exp.found != null) add(2.5, 'Close the experience gap',
      'The job asks for ' + exp.required + '+ years; your resume shows about ' + exp.found + '. Put internships, freelance work and long projects with dates under Experience.');
    var listed = rep.skills.filter(function (s) { return s.status === 'listed'; });
    if (listed.length) add(2, 'Prove the skills you only list',
      'These appear only in your skills list. Mention each one in a bullet that says what you built or improved with it.',
      listed.slice(0, 6).map(function (s) { return s.skill; }));
    var near = rep.skills.filter(function (s) { return s.status === 'implied' || s.status === 'related'; });
    if (near.length) add(2, "Use the job's exact words",
      'ATS software looks for the exact names in the job post. Write them out where they are true.',
      near.slice(0, 6).map(function (s) { return s.status === 'implied' ? 'Write "' + s.skill + '" (you list ' + s.via + ')' : 'Job wants ' + s.skill + '; you have ' + s.via + ' (mention it only if you have used it)'; }));
    var kwMiss = rep.keywords.filter(function (k) { return k.status === 'missing'; });
    if (kwMiss.length >= 2) add(1.5, 'Echo the key terms of this job',
      'These words matter in this posting and are missing from your resume. Use them where they honestly describe your work.',
      kwMiss.slice(0, 6).map(function (k) { return k.term; }));
    ['personal', 'weak', 'verbs', 'sections', 'objective', 'length', 'links', 'dates', 'pronouns', 'buzzwords', 'repeats'].forEach(function (id) {
      var c = rep.checks.filter(function (x) { return x.id === id && x.status !== 'pass'; })[0];
      if (!c) return;
      var imp = { personal: 1.8, weak: 1.6, verbs: 1.6, sections: 2.2, objective: 1, length: 1.2, links: 1, dates: 1.2, pronouns: 0.6, buzzwords: 0.6, repeats: 0.5 }[id];
      if (c.status === 'fail') imp += 0.5;
      add(imp, c.label, c.detail);
    });
    var edu = rep.requirements.education;
    if (edu && !edu.ok && edu.found) add(1.5, 'Education requirement', 'The job asks for a ' + edu.required + ' degree; your resume shows ' + edu.found + '. Apply anyway if the rest fits, and lead with skills and projects.');
    if (missPref.length) add(1, 'Nice-to-have skills to learn next', 'Not required, but they would make you stand out for this job.', missPref.slice(0, 5).map(function (s) { return s.label; }));
    fixes.sort(function (a, b) { return b.impact - a.impact; });
    return fixes.slice(0, 8).map(function (f) { return { impact: f.impact >= 2.5 ? 'high' : f.impact >= 1.5 ? 'medium' : 'low', title: f.title, detail: f.detail, items: f.items }; });
  }

  // ---------------------------------------------------------------- batch ranking
  function guessName(text) {
    var lines = normalize(text).split('\n');
    for (var i = 0; i < Math.min(lines.length, 4); i++) {
      var l = lines[i].replace(/\s*[|,].*$/, '').trim();
      if (!l) continue;
      if (/^[A-Za-z][A-Za-z.' ]{2,40}$/.test(l) && l.split(/\s+/).length >= 2 && l.split(/\s+/).length <= 4 && !headingOf(l) && !/\b(?:resume|curriculum|vitae|cv)\b/i.test(l)) {
        return l.split(/\s+/).map(function (p) { return p.length > 1 && p === p.toUpperCase() ? cap(p.toLowerCase()) : p; }).join(' ');
      }
    }
    return null;
  }

  function rank(resumes, jdText, opts) {
    var jd = prepareJD(jdText, opts && opts.today);
    var rows = resumes.map(function (r) {
      var rep = analyze(r.text, jd, opts);
      if (rep.error) return { file: r.name, name: r.name, error: rep.message, score: -1 };
      return {
        file: r.name, name: guessName(r.text) || r.name, score: rep.score, grade: rep.grade,
        skills: rep.parts[0].score, missing: missingSkills(rep.skills, false),
        email: rep.contact.email, phone: rep.contact.phone,
        years: rep.requirements.experience ? rep.requirements.experience.found : null, report: rep
      };
    });
    rows.sort(function (a, b) { return b.score - a.score; });
    var ok = rows.filter(function (x) { return !x.error; });
    var coverage = jd.items.map(function (it, i) {
      var have = ok.filter(function (x) { return x.report.skills[i] && x.report.skills[i].credit >= 0.75; }).length;
      return { label: it.label, level: it.level, have: have, total: ok.length, pct: ok.length ? round(100 * have / ok.length) : 0 };
    });
    return { rows: rows, coverage: coverage, jdTitle: jd.title, skillCount: jd.items.length };
  }

  function csv(result) {
    function q(v) { v = v == null ? '' : String(v); return /[",\n]/.test(v) || /^[=+\-@]/.test(v) ? '"' + (/^[=+\-@]/.test(v) ? "'" : '') + v.replace(/"/g, '""') + '"' : v; }
    var out = [['Rank', 'Candidate', 'File', 'Score', 'Skills match %', 'Missing required skills', 'Email', 'Phone', 'Years of experience'].join(',')];
    var n = 0;
    result.rows.forEach(function (x) {
      if (x.error) { out.push(['', q(x.name), q(x.file), '', '', q(x.error), '', '', ''].join(',')); return; }
      n++;
      out.push([n, q(x.name), q(x.file), x.score, x.skills == null ? '' : x.skills, q(x.missing.join('; ')), q(x.email), q(x.phone), x.years == null ? '' : x.years].join(','));
    });
    return out.join('\r\n');
  }

  function reportText(rep, brand) {
    var L = [];
    L.push((brand || 'SiftCV') + ' match report' + (rep.jdTitle ? ' for "' + rep.jdTitle + '"' : ''));
    L.push('Score: ' + rep.score + '/100 (' + rep.grade + ')');
    L.push(rep.parts.map(function (p) { return p.label + ': ' + (p.score == null ? 'n/a' : p.score + '%'); }).join(' | '));
    var miss = rep.skills.filter(function (s) { return s.status === 'missing'; }).map(function (s) { return s.label + (s.level === 'preferred' ? ' (nice to have)' : ''); });
    if (miss.length) L.push('Missing skills: ' + miss.join(', '));
    var got = rep.skills.filter(function (s) { return s.status === 'matched' || s.status === 'listed'; }).map(function (s) { return s.skill; });
    if (got.length) L.push('Matched skills: ' + got.join(', '));
    L.push('');
    L.push('Top fixes:');
    rep.fixes.forEach(function (f, i) { L.push((i + 1) + '. ' + f.title + ': ' + f.detail + (f.items.length ? ' (' + f.items.join('; ') + ')' : '')); });
    if (rep.rewrites.length) {
      L.push('');
      L.push('Bullet rewrites (replace [N] and [X] with your real numbers, and keep only what is true):');
      rep.rewrites.forEach(function (w) { L.push('- ' + w.before); L.push('  -> ' + w.after); });
    }
    return L.join('\n');
  }

  // ---------------------------------------------------------------- samples
  var SAMPLE_JD = [
    'Data Analyst (0-2 years)',
    'Greenleaf Grocers Pvt. Ltd. | Bengaluru (Hybrid)',
    '',
    'About the role',
    'Greenleaf is an online grocery company. You will turn order and customer data into clear dashboards and insights for our operations and marketing teams.',
    '',
    "What you'll do",
    '\u2022 Write SQL queries to pull and clean data from our PostgreSQL warehouse',
    '\u2022 Build and maintain Power BI dashboards for daily sales, delivery time and customer retention',
    '\u2022 Analyse order funnels and run A/B tests on app features with the product team',
    '\u2022 Automate weekly MIS reports using Python (Pandas)',
    '\u2022 Present findings to business stakeholders in simple language',
    '',
    'Requirements',
    "\u2022 Bachelor's degree in any field (B.Tech, B.Sc, B.Com or similar)",
    '\u2022 0-2 years of experience in data analysis (internships count)',
    '\u2022 Strong SQL and Excel (pivot tables, VLOOKUP)',
    '\u2022 Python with Pandas for data cleaning',
    '\u2022 Power BI or Tableau',
    '\u2022 Good grasp of statistics: averages, distributions, hypothesis testing',
    '\u2022 Clear written and verbal communication in English',
    '',
    'Nice to have',
    '\u2022 Google Analytics or Mixpanel',
    '\u2022 dbt or Airflow'
  ].join('\n');

  var SAMPLE_RESUME = [
    'Aarav Sharma',
    'Bengaluru, Karnataka | +91 55555 01234 | aarav.sample@example.com | linkedin.com/in/aarav-sample',
    '',
    'Career Objective',
    'To work in a challenging environment where I can utilize my skills for the growth of the organization.',
    '',
    'Education',
    'B.Com (Computer Applications), City College of Commerce, Bengaluru | 2021 - 2024 | CGPA 8.1/10',
    '',
    'Technical Skills',
    'SQL (MySQL), Python, Pandas, NumPy, Excel (Pivot Tables, VLOOKUP), Tableau, PowerPoint',
    '',
    'Experience',
    'Data Analyst Intern | Northstar Mart | Jun 2024 - Nov 2024',
    '\u2022 Responsible for preparing weekly sales reports in Excel for 120 stores',
    '\u2022 Worked on cleaning order data using Python and Pandas',
    '\u2022 Built a Tableau dashboard to track delivery delays, used by the operations team daily',
    '\u2022 Helped the marketing team with customer segmentation',
    '',
    'Projects',
    'Food Delivery Analysis | MySQL, Python',
    '\u2022 Analysed 50,000 food delivery orders in MySQL to find peak hours and causes of late deliveries',
    '\u2022 Created charts in Python (Matplotlib) to show how delivery time changes by area',
    '',
    'Certifications',
    'Google Data Analytics Professional Certificate (Coursera)',
    '',
    'Personal Details',
    'Date of Birth: 14/02/2003',
    "Father's Name: Rajesh Sharma",
    'Marital Status: Single',
    '',
    'Declaration',
    'I hereby declare that the above information is true to the best of my knowledge.'
  ].join('\n');

  var api = {
    analyze: analyze, prepareJD: prepareJD, rank: rank, csv: csv, reportText: reportText,
    rewriteBullet: rewriteBullet, normalize: normalize, stem: stem, guessName: guessName,
    skillsIn: function (text) { return uniq(findSkills(normalize(text), null).hits.map(function (h) { return taxonomy().list[h.id].name; })); },
    taxonomy: taxonomy, parseResume: parseResume, monthsFromRanges: monthsFromRanges, eduLevels: eduLevels,
    CATEGORIES: CAT, SAMPLE_JD: SAMPLE_JD, SAMPLE_RESUME: SAMPLE_RESUME
  };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.SiftEngine = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
