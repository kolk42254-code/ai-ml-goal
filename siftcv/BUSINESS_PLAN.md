# SiftCV business plan

## Read this first

- No code can guarantee a $10 million business. A business is "worth $10 million" only when someone would pay that much for it, and that needs many customers paying every month, for years.
- What is built: the product, plans and prices, payment options, license keys, and the privacy, terms and refund pages.
- What is not built: customers. Getting them is the real work, and only you can do it.
- Numbers marked **assumption** are my estimates, not facts. Facts that change over time have a source at the end.

## 1. What SiftCV is

- A resume and job match checker. Paste or upload a resume (PDF, Word .docx or text) and a job post, and it shows:
  - a match score out of 100,
  - the skills that are missing, close or matched,
  - the job's key terms,
  - 14 resume quality checks,
  - the experience and education the job asks for,
  - stronger rewrites of weak bullet points.
- Recruiters and colleges can rank many resumes against one job, see who has each skill, and export the ranking as a spreadsheet.
- Everything runs inside the browser. Resumes are never uploaded, so there are no server costs, no storage and no data leak risk on our side.
- Privacy is the selling point for organisations. They cannot freely upload student or candidate data to unknown websites. India's data protection rules (DPDP Rules 2025) were notified on 14 November 2025 and roll out over 18 months. Use this as a talking point, not as legal advice.

## 2. Who pays

| Customer | Plan | Price | Why they pay |
|---|---|---|---|
| Job seekers | Pro | ₹99 a month | Unlimited checks, all bullet rewrites, print. |
| Recruiters and staffing agencies | Team | ₹1,999 a month | Rank up to 500 resumes at once, skill coverage, spreadsheet export, no uploads. |
| College placement cells and training institutes | Team, sold as a yearly deal | Your quote, for example ₹1,00,000 a year with workshops | Get a whole batch placement-ready. Rank students for each drive. |

- The money is in the last two rows. One college deal at ₹1,00,000 a year equals 84 Pro users paying for a full year.
- The job-seeker market is crowded. Indian tools such as Shortlistd, ATSMeter and ShortlistAI already exist, and many are free. Treat Pro as a word-of-mouth channel, not the main income.
- People do pay for this kind of tool. Review sites list Jobscan, a US resume checker, at about $49.95 a month (not confirmed on Jobscan's own site).

## 3. The $10 million math

- **Assumption:** small software businesses are often valued at about 3 to 5 times their yearly revenue. Buyers decide the real number, and it can be lower.
- $10,000,000 ÷ 5 = **$2.0 million a year**. $10,000,000 ÷ 3 = **$3.33 million a year**.
- **Assumption:** ₹90 per US dollar. The rates I found ranged from about ₹84 to ₹96, so check today's rate.
- At ₹90 per dollar, the target is **₹18 crore to ₹30 crore a year**.

One mix that reaches the low end of that target:

| Source | How many | Price | Per year |
|---|---|---|---|
| Colleges and institutes | 1,000 | ₹1,00,000 a year | ₹10.0 crore |
| Recruiter Team plans | 3,000 | ₹1,999 a month | ₹7.2 crore |
| Pro users | 20,000 | ₹99 a month | ₹2.4 crore |
| **Total** | | | **₹19.6 crore (about $2.17 million)** |

- Payment fees: Razorpay lists 2% plus GST on the fee for most domestic payments, which is 2.36%. On ₹19.6 crore that is about ₹0.46 crore.
- 1,000 colleges is about 2% of the 48,246 colleges counted in AISHE 2023-24.
- Expect this to take years, not months, and most businesses like this never get there. A realistic first-year goal is ₹1 to 2 lakh a month. For example, 5 colleges, 40 Team plans and 300 Pro users give about ₹1.5 lakh a month.

## 4. Your first 30 days

**Week 1: go live**
1. Put the site online (see [README.md](README.md), "Put it online").
2. Make your keys with the license tool and paste the public key into `js/config.js`.
3. Set up payments: Razorpay Payment Pages (best) or your UPI ID (simple, manual). Fill in your name, city, email and WhatsApp number in `js/config.js`.
4. Buy a Pro plan yourself once, to test the whole path: pay, issue a key, activate it.

**Week 2: talk to buyers**
1. Make a list of 30 colleges and 30 recruiters or staffing agencies near you. Start with people you can reach on WhatsApp or LinkedIn.
2. Have 20 conversations. Ask the placement officer or recruiter how they shortlist resumes today, and how long it takes.
3. Offer a free 30-day Team key to anyone who will try it on a real job post.

**Week 3: show it working**
1. Run 2 free resume workshops at colleges, using the Check page live on students' resumes.
2. For recruiters, rank their real batch of resumes in front of them. The value is the time they save.
3. Write down every objection and every feature they ask for.

**Week 4: ask for money**
1. Goal: 2 paying organisations and 20 Pro users.
2. Ask each free user directly: "Will you pay ₹1,999 a month for this?" A "no" with a reason is useful too.

## 5. Stop or change rules (my suggestion)

- After 60 days: if fewer than 3 organisations have paid anything, change the buyer (for example, training institutes instead of colleges) or the price. Do not just add features.
- After 6 months: if revenue is below ₹50,000 a month, the $10 million path is not working. Keep it as side income, or stop.
- Each week, count: conversations held, free trials started, paying customers, revenue, customers who left.

## 6. Risks

1. **Crowded market.** Many free resume checkers exist. Job-seeker sales alone will not make big money.
2. **Keys are checked in the browser.** A technical person can bypass them. That is fine for honest buyers, but sell organisations the service too (workshops, support, invoices), not only a key.
3. **The score is an estimate.** It is rule-based, not a real applicant tracking system. Never promise interviews or shortlists. The app already says this.
4. **Payment account.** Razorpay asks for KYC and your website details. Its India docs list About, Contact, Pricing, Terms, Privacy and Refund pages, while its newer FAQ says policy pages are no longer needed at onboarding from 1 January 2026. The app has these pages either way. Check what your dashboard asks for.
5. **Hosting rules.** GitHub's docs say free GitHub Pages must not be used to run an online business or commercial SaaS. Host the paid version elsewhere (the README uses Cloudflare Pages).
6. **Tax.** Once your sales cross the GST registration limit, you must register and charge GST. Ask a chartered accountant before your first large invoice.
7. **Losing the private key.** Without it you cannot issue keys, and a new key pair cancels every key already sold. Keep a backup copy.
8. **One person.** Sales, support and the product all depend on you. Write down how you issue keys and answer customers so someone can help later.

## Sources

- Jobscan price on review sites (not confirmed on Jobscan's site): [Resumly](https://resumly.ai/answers/is-jobscan-worth-it), [PitchMeAI](https://pitchmeai.com/blog/jobscan-pricing-plans)
- Indian competitors: [Shortlistd](https://www.producthunt.com/products/shortlistd), [ATSMeter](https://www.producthunt.com/products/atsmeter), [ShortlistAI](https://chromewebstore.google.com/detail/shortlistai-assistant/khechfcaojdnompddcgheiioobledncn), [Tribune India article](https://www.tribuneindia.com/news/business/ai-powered-resume-tools-are-helping-indian-job-seekers-land-more-interviews)
- DPDP Rules 2025: [PIB press release](https://pib.gov.in/PressReleasePage.aspx?PRID=2190655), [YourStory](https://yourstory.com/2025/11/digital-personal-data-protection-dpdp-rules-2025-rollout-over-18-months)
- College count, AISHE 2023-24: [Deccan Herald](https://www.deccanherald.com/education/seven-out-of-10-colleges-in-india-are-privately-managed-art-remains-most-popular-stream-aishe-report-4067474), [PIB factsheet](https://pib.gov.in/FactsheetDetails.aspx?Id=150983)
- Razorpay fees and website requirements: [Pricing](https://razorpay.com/pricing/), [Business website details](https://razorpay.com/docs/payments/dashboard/account-settings/business-website-details?preferred-country=IN), [Payments FAQ](https://razorpay.com/docs/payments/faqs.md)
- Hosting: [GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits), [Cloudflare Pages limits](https://developers.cloudflare.com/pages/platform/limits/)
- Exchange rate range: [Wise](https://wise.com/in/currency-converter/usd-to-inr-rate), [PolicyBazaar](https://www.policybazaar.com/currency/converter/usd-to-inr/)
