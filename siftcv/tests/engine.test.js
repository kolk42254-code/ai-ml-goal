// Engine tests. Run: node --test tests/
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const E = require('../js/engine.js');
const S = require('../js/skills.js');

const TODAY = new Date(2026, 11, 12);
const fx = (n) => fs.readFileSync(path.join(__dirname, 'fixtures', n), 'utf8');
const run = (resume, jd) => E.analyze(resume, jd, { today: TODAY });
const skillsIn = (t) => E.skillsIn(t);

test('taxonomy compiles: no alias clashes, all links resolve', () => {
  const t = E.taxonomy();             // throws on a clash or an unknown name
  assert.equal(t.list.length, S.SKILLS.length);
  assert.ok(t.list.length >= 600);
  for (const e of t.list) assert.ok(E.CATEGORIES[e.cat], e.name + ' has a known category');
  for (const g of S.GROUPS) for (const n of g) assert.ok(t.byName[n], 'group member ' + n);
});

test('every unambiguous skill is found by its own name', () => {
  const t = E.taxonomy();
  // These are deliberately not matched alone: everyday words or umbrella names.
  const ALONE_OK = new Set(['Assembly', 'Monitoring', 'Security Certification', 'Surveying', 'Maintenance',
    'Financial Data Tools', 'Sourcing', 'SEM', 'Outlook', 'ML Algorithms']);
  const miss = t.list.filter((e) => !e.ctx.length && !ALONE_OK.has(e.name) &&
    skillsIn('Skills used: ' + e.name + '.').indexOf(e.name) < 0).map((e) => e.name);
  assert.deepEqual(miss, []);
});

test('aliases map to the right skill', () => {
  const got = skillsIn('JS, ReactJS, sklearn, ML, Node.js, k8s, Postgres, GCP, CI/CD, MS Excel, Gen AI, scikit learn');
  for (const n of ['JavaScript', 'React', 'scikit-learn', 'Machine Learning', 'Node.js', 'Kubernetes', 'PostgreSQL',
    'Google Cloud', 'CI/CD', 'Excel', 'Generative AI']) assert.ok(got.includes(n), n + ' in ' + got);
  assert.deepEqual(skillsIn('Power BI, power-bi, PowerBI'), ['Power BI']);
  assert.ok(skillsIn('Built REST APIs').includes('REST APIs'));
});

test('everyday words are not mistaken for skills', () => {
  assert.ok(!skillsIn('I excel at teamwork').includes('Excel'));
  assert.ok(!skillsIn('Go-to-market strategy').includes('Go'));
  assert.deepEqual(skillsIn('Our R&D department'), []);
  assert.deepEqual(skillsIn('Chennai, Tamil Nadu'), []);
  assert.deepEqual(skillsIn('Spring 2024 semester'), []);
  assert.deepEqual(skillsIn('Cleared JEE Main 2020'), []);
  assert.deepEqual(skillsIn('Go to the office daily'), []);
  assert.deepEqual(skillsIn('Sem 5 project'), []);
  assert.ok(!skillsIn('Objective\nC-level executives').includes('Objective-C'));
});

test('ambiguous names count next to other skills', () => {
  assert.deepEqual(skillsIn('Languages: Go, Rust, Python'), ['Go', 'Rust', 'Python']);
  assert.deepEqual(skillsIn('C, C++, Java'), ['C', 'C++', 'Java']);
  assert.ok(skillsIn('Used R for regression with Python').includes('R'));
  assert.ok(skillsIn('Fluent in Tamil and English').includes('Tamil'));
  // In a resume, a bare ambiguous name in the Skills section counts.
  const rep = run('Ravi Verma\nravi.sample@example.com | +91 55555 01111\n\nSkills\nGo\n\nProjects\n- Built 3 command line tools in Go and Python for log parsing, used by 40 classmates\n- Wrote a URL shortener that handled 2,000 links\n\nEducation\nB.Tech CSE 2020 - 2024',
    'Backend Engineer\nRequirements\n- Strong Go programming and Python experience\n- Build REST APIs and command line tools for our platform team\n- B.Tech or equivalent');
  assert.ok(rep.resumeSkills.includes('Go'));
});

test('sample report is sensible', () => {
  const r = run(E.SAMPLE_RESUME, E.SAMPLE_JD);
  assert.ok(r.score >= 50 && r.score <= 70, 'sample score ' + r.score);
  assert.equal(r.grade, r.score >= 65 ? 'Good match' : 'Fair match');
  const by = Object.fromEntries(r.skills.map((s) => [s.label, s]));
  assert.equal(by['SQL'].status, 'matched');                    // proven via MySQL in projects
  assert.equal(by['Power BI or Tableau'].status, 'matched');    // the OR accepts Tableau
  assert.equal(by['Power BI'].status, 'related');               // the team itself uses Power BI
  assert.equal(by['PostgreSQL'].status, 'related');
  assert.equal(by['Pivot Tables'].status, 'listed');            // only in the skills list
  assert.equal(by['Statistics'].status, 'missing');
  assert.equal(by['Google Analytics or Mixpanel'].level, 'preferred');
  assert.equal(r.requirements.experience.required, 0);          // "0-2 years" means freshers welcome
  assert.equal(r.requirements.experience.found, 0.5);           // Jun-Nov 2024 internship
  assert.equal(r.requirements.education.ok, true);
  const ids = Object.fromEntries(r.checks.map((c) => [c.id, c.status]));
  assert.equal(ids.personal, 'fail');
  assert.equal(ids.objective, 'warn');
  assert.equal(ids.quantified, 'warn');
  assert.equal(ids.contact, 'pass');
  assert.ok(r.fixes.length >= 5 && r.fixes[0].impact === 'high');
  assert.ok(r.rewrites.some((w) => w.after.startsWith('Prepared weekly sales reports')));
});

test('scores separate good, weak and wrong matches', () => {
  const strongData = run(fx('resume_data_strong.txt'), E.SAMPLE_JD).score;
  const strongJava = run(fx('resume_java_strong.txt'), fx('jd_java_backend.txt')).score;
  const fresherJava = run(fx('resume_fresher_cs.txt'), fx('jd_java_backend.txt')).score;
  const wrong = [
    run(E.SAMPLE_RESUME, fx('jd_nurse.txt')).score,
    run(fx('resume_java_strong.txt'), fx('jd_nurse.txt')).score,
    run(fx('resume_data_strong.txt'), fx('jd_java_backend.txt')).score,
    run(fx('resume_java_strong.txt'), E.SAMPLE_JD).score,
    run(fx('resume_fresher_cs.txt'), fx('jd_naukri_style.txt')).score
  ];
  assert.ok(strongData >= 80, 'strong data ' + strongData);
  assert.ok(strongJava >= 80, 'strong java ' + strongJava);
  assert.ok(fresherJava < 50, 'fresher vs java ' + fresherJava);
  for (const w of wrong) assert.ok(w < 40, 'wrong-field score ' + w);
});

test('required skills weigh more than nice-to-haves', () => {
  const jd = 'QA Engineer\nRequirements\n- Selenium and Java for test automation\n- Write test cases and report bugs in JIRA\nNice to have\n- Cypress\n- Postman';
  const base = 'Asha Rao\nasha.sample@example.com | +91 55555 02222\n\nSkills\n%S\n\nExperience\nQA Intern | Sample Labs | Jan 2025 - Jun 2025\n- Automated 40 test cases with %S, cutting regression time by 30%\n\nEducation\nB.E. 2021 - 2025';
  const req = run(base.replace(/%S/g, 'Selenium, Java'), jd).parts[0].score;
  const nice = run(base.replace(/%S/g, 'Cypress, Postman'), jd).parts[0].score;
  assert.ok(req > nice, `required ${req} > nice ${nice}`);
});

test('job requirement levels and OR groups', () => {
  const jd = E.prepareJD(fx('jd_naukri_style.txt'), TODAY);
  assert.ok(jd.items.every((i) => i.level === 'required'), 'Naukri "Preferred candidate profile" means required');
  assert.equal(jd.req.years, 1);
  const traps = E.prepareJD(fx('jd_sales_traps.txt'), TODAY);
  const names = traps.items.map((i) => i.label);
  assert.ok(names.includes('Excel') && names.includes('Tamil') && names.includes('Lead Generation'));
  assert.ok(!names.includes('R') && !names.includes('Go') && !names.includes('Spring'));
  assert.ok(!traps.keywords.some((k) => /nadu|chennai/.test(k.term)), 'places are not keywords');
});

test('years of experience asked for', () => {
  const y = (line) => E.prepareJD('Engineer\nRequirements\n- ' + line + '\n- Python and SQL for reporting work', TODAY).req.years;
  assert.equal(y('3-5 years of experience in backend work'), 3);
  assert.equal(y('5+ years of experience'), 5);
  assert.equal(y('Minimum 2 years of experience'), 2);
  assert.equal(y('0-2 years of experience'), 0);
  assert.equal(y('Freshers can apply'), 0);
  assert.equal(y('Experience: 2 to 4 yrs'), 2);
  assert.equal(y('Age 21-30 years'), null);
  assert.equal(y('Freshers need not apply. 3+ years required'), 3);
});

test('resume experience months', () => {
  const m = (lines) => E.monthsFromRanges(lines, TODAY);
  assert.equal(m(['Intern | Jun 2024 - Nov 2024']), 6);
  assert.equal(m(['Engineer | Jan 2025 - Present']), 24);            // Jan 2025 .. Dec 2026
  assert.equal(m(['A | Jan 2023 - Dec 2023', 'B | Jun 2023 - Mar 2024']), 15);  // overlap merged
  assert.equal(m(['Analyst | 03/2022 - 02/2023']), 12);
  assert.equal(m(["Intern | Jun '23 - Aug '23"]), 3);
  assert.equal(m(['Intern | 2 months']), 2);
  assert.equal(m(['No dates here']), null);
});

test('education levels', () => {
  assert.deepEqual(E.eduLevels('B.Tech in CSE'), [2]);
  assert.deepEqual(E.eduLevels('MBA (Finance)'), [3]);
  assert.deepEqual(E.eduLevels('12th CBSE 85%'), [0.5]);
  assert.deepEqual(E.eduLevels('B.E. Mechanical'), [2]);
  assert.deepEqual(E.eduLevels('I use MS Excel'), []);     // "MS" alone is not a master's degree
});

test('quality checks catch common Indian resume issues', () => {
  const r = run(fx('resume_fresher_cs.txt'), fx('jd_java_backend.txt'));
  const c = Object.fromEntries(r.checks.map((x) => [x.id, x]));
  assert.equal(c.personal.status, 'fail');
  assert.ok(c.personal.items.includes('date of birth') && c.personal.items.includes('a declaration'));
  assert.equal(c.objective.status, 'warn');
  assert.equal(c.buzzwords.status, 'warn');
  assert.notEqual(c.weak.status, 'pass');
  assert.equal(c.contact.status, 'warn');        // email and phone, no LinkedIn
  assert.equal(r.requirements.experience.ok, false);
  assert.ok(r.requirements.experience.found > 0 && r.requirements.experience.found < 0.2);  // a 1-month internship
});

test('copied job text is flagged', () => {
  const jd = fx('jd_java_backend.txt');
  const resume = 'Kiran Das\nkiran.sample@example.com | +91 55555 03333\n\nSummary\nDesign and build REST APIs and microservices in Java 17 with Spring Boot. Write clean, tested code with JUnit and Mockito. Publish and consume events with Kafka. Ship with Docker on AWS through CI/CD pipelines.\n\nExperience\nDeveloper | Sample Co | Jan 2023 - Present\n- Built 4 services used by 2,000 shops\n\nEducation\nB.Tech 2018 - 2022';
  const c = run(resume, jd).checks.find((x) => x.id === 'copied');
  assert.equal(c.status, 'fail');
});

test('bullet rewrites', () => {
  const w = (b) => { const r = E.rewriteBullet(b); return r && r.after; };
  assert.equal(w('Responsible for managing a team of 5 interns'), 'Managed a team of 5 interns');
  assert.equal(w('Worked on developing REST APIs for the mobile app'), 'Developed REST APIs for the mobile app, used by [N] users');
  assert.equal(w('Assisted in testing the payment module'), 'Tested the payment module, catching [N] defects before release');
  assert.equal(w('Helped organize a college fest for 2000 students'), 'Contributed to organizing a college fest for 2000 students');
  assert.equal(w('Was responsible for handling customer complaints'), 'Handled customer complaints, resolving [N] a week');
  assert.equal(w('I worked on writing blog posts for the website'), 'Wrote blog posts for the website, reaching [N] readers a month');
  assert.equal(w('Helped the HR team with onboarding'), 'Supported the HR team with onboarding [add the result: a number, % or \u20B9 amount]');
  assert.equal(w('Built a dashboard that cut reporting time by 30%'), null);
});

test('text normalisation', () => {
  assert.equal(E.normalize('Skills\u00A0:\u200B Python\r\n\u2022Java \u25CF SQL'), 'Skills : Python\n\u2022 Java\n\u2022 SQL');
  assert.equal(E.normalize('\uF0B7 Built X'), '\u2022 Built X');
  assert.equal(E.normalize('\u00B7 Led Y'), '\u2022 Led Y');
  assert.equal(E.normalize('caf\u00E9 \u2013 ok'), 'caf\u00E9 - ok');
});

test('bad input is reported, not crashed on', () => {
  assert.equal(run('', E.SAMPLE_JD).error, 'resume-short');
  assert.equal(run(E.SAMPLE_RESUME, 'Analyst').error, 'jd-short');
  assert.equal(run(null, undefined).error, 'resume-short');
  const junk = run('x '.repeat(200), '\u2022 '.repeat(50) + ' requirements python sql excel '.repeat(3));
  assert.ok(junk.error || typeof junk.score === 'number');
});

test('results are deterministic', () => {
  assert.deepEqual(run(E.SAMPLE_RESUME, E.SAMPLE_JD), run(E.SAMPLE_RESUME, E.SAMPLE_JD));
});

test('batch ranking, coverage and CSV', () => {
  const res = E.rank([
    { name: 'a.pdf', text: fx('resume_fresher_cs.txt') },
    { name: 'b.pdf', text: fx('resume_java_strong.txt') },
    { name: 'c.txt', text: 'too short' }
  ], fx('jd_java_backend.txt'), { today: TODAY });
  assert.equal(res.rows[0].name, 'Rohan Mehta');
  assert.equal(res.rows[1].name, 'Rahul Kumar');
  assert.ok(res.rows[2].error);
  assert.equal(res.coverage.find((c) => c.label === 'Java').pct, 100);
  const csv = E.csv(res);
  assert.match(csv.split('\r\n')[1], /^1,Rohan Mehta,b\.pdf,\d+,/);
  // spreadsheet formula injection is neutralised
  const evil = E.csv({ rows: [{ name: '=HYPERLINK("x")', file: 'e.pdf', score: 1, skills: 1, missing: ['+cmd'], email: '@x', phone: '-1', years: 0 }] });
  assert.ok(!/,=|,\+|,@|,-1/.test(evil.split('\r\n')[1]), evil);
});

test('report text for copy/share', () => {
  const t = E.reportText(run(E.SAMPLE_RESUME, E.SAMPLE_JD), 'SiftCV');
  assert.match(t, /^SiftCV match report for "Data Analyst \(0-2 years\)"/);
  assert.match(t, /Score: \d+\/100/);
  assert.match(t, /Top fixes:/);
});

test('names are guessed from the top of a resume', () => {
  assert.equal(E.guessName(E.SAMPLE_RESUME), 'Aarav Sharma');
  assert.equal(E.guessName('RAHUL KUMAR\nEmail: r@example.com'), 'Rahul Kumar');
  assert.equal(E.guessName('Curriculum Vitae\nAnita Desai\nPune'), 'Anita Desai');
  assert.equal(E.guessName('Resume'), null);
});

test('fast enough for 500 resumes on a phone', () => {
  const jd = E.prepareJD(fx('jd_java_backend.txt'), TODAY);
  const texts = [fx('resume_java_strong.txt'), fx('resume_fresher_cs.txt'), fx('resume_data_strong.txt'), E.SAMPLE_RESUME];
  const t0 = Date.now();
  for (let i = 0; i < 500; i++) E.analyze(texts[i % 4], jd, { today: TODAY });
  const ms = Date.now() - t0;
  assert.ok(ms < 5000, '500 resumes took ' + ms + ' ms');
});
