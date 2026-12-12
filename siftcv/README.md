# SiftCV

A private resume and job match checker. Paste or upload a resume and a job post to get a match score out of 100, the missing skills, resume quality checks and stronger bullet points. Recruiters and colleges can rank many resumes for one job. Everything runs in the browser: resumes are never uploaded.

The business side (who pays, prices, the $10 million math, the first 30 days, risks) is in [BUSINESS_PLAN.md](BUSINESS_PLAN.md).

## What's inside

| File / folder | What it is |
|---|---|
| `index.html`, `css/`, `fonts/`, `icons/` | The page, its styles, the Red Hat fonts (SIL Open Font License) and app icons |
| `js/config.js` | **Your settings**: business details, payment links or UPI ID, prices, free limits, license public key |
| `js/engine.js` | The matcher: reads the job post, finds skills and key terms, scores the resume, writes the fixes and bullet rewrites |
| `js/skills.js` | The skills list (616 skills with their other names). Add skills here |
| `js/files.js` | Reads PDF (with pdf.js), Word .docx and text files in the browser |
| `js/license.js` | Checks license keys with the browser's built-in crypto |
| `js/app.js` | The screens: check, rank, pricing, policies |
| `vendor/pdfjs/` | Mozilla pdf.js 6.5.438 (Apache-2.0 license) |
| `sw.js`, `manifest.webmanifest` | Offline support and "install as app" |
| `tools/license_tool.py` | Makes license keys for paying customers. Pure Python, works in Pydroid 3 |
| `tests/` | Tests for the matcher, the keys, the key tool and the whole page |

## Run it on your computer

You need Python 3.

```bash
cd siftcv
python3 -m http.server 8000
```

Open http://localhost:8000 in your browser. On Windows, type `python` instead of `python3`.

Open it through `http://` like this, not by double-clicking `index.html`. Browsers block the PDF reader on `file://` pages (pasting text still works).

## Put it online

Use a static host that allows commercial sites. Do not use free GitHub Pages for the paid version: GitHub's rules say Pages must not be used to run an online business or commercial SaaS ([GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)).

Cloudflare Pages is one free option:

1. Create a Cloudflare account and a Pages project.
2. Either connect this GitHub repository and set the **build output directory** to `siftcv` with no build command, or upload the `siftcv` folder directly.
3. Put the address you get into `siteUrl` in `js/config.js`, so share messages link to your site.

Cloudflare's screens change, so follow its current guide: [Cloudflare Pages docs](https://developers.cloudflare.com/pages/).

## Switch on paid plans

### 1. Make your keys (once)

```bash
python3 tools/license_tool.py keygen
```

- It prints a **public key**. Paste it into `licensePublicKey` in `js/config.js`.
- It saves the **private key** in a folder named `siftcv-keys` in your home folder. Keep it secret and keep a backup copy. Anyone with this file can make paid keys, and if you lose it you cannot make new keys for your customers.
- Never put the private key inside the website folder or the repository.
- In Pydroid 3 on Android, open `license_tool.py` and press the play button. You get a menu.

### 2. Choose how people pay

Fill in **one** of these in `js/config.js`:

- **Payment links** (best, receipts are automatic): make one payment page per plan with a payment gateway such as Razorpay, and paste the links into `paymentLinks.pro` and `paymentLinks.team`.
- **UPI** (simple, manual): put your UPI ID in `upiId`. Buyers pay and send you a screenshot, you check the payment, then send the key.

Also fill in `businessName`, `businessAddress`, `supportEmail` and `whatsappNumber`. They appear on the Policies page, which payment gateways look at during KYC.

### 3. When someone pays, send them a key

```bash
python3 tools/license_tool.py issue --plan pro --days 31 --to "Asha (asha@example.com)"
python3 tools/license_tool.py issue --plan team --days 365 --to "Sample College TPO"
```

It prints the key and a ready-to-send message. Every key is saved in `siftcv-keys/licenses_issued.csv`.

The buyer opens Pricing, pastes the key under "Have a key?" and presses Activate. The key works until its end date, in each browser where they paste it.

To cancel a key (for example after a refund), copy its `id` from `licenses_issued.csv` into `revokedLicenseIds` in `js/config.js`.

## How the score works

- Skills the job asks for: 50%. Required skills count more than nice-to-have ones, and a skill named in the job title counts more. If the job lists fewer than 4 known skills, this part counts less.
- The job's other key terms: 15%.
- Resume quality checks: 20% (14 checks, for example numbers in bullets, action verbs, contact details and personal details).
- Experience and education asked for: 15%.
- A part that cannot be measured is left out, and the rest are reweighted.
- Grades: 80 and above Strong, 65 to 79 Good, 50 to 64 Fair, below 50 Low match.

## Tests

```bash
cd siftcv
npm test                # matcher and license checks (tested with Node.js 22)
npm run test:python     # the key tool
npm run test:ui         # the whole page in a real browser
```

The page tests need Playwright with Chromium once: `npm i -D playwright` then `npx playwright install chromium`.

## Limits

- It cannot read scanned resumes (pictures of text), old Word `.doc` files, or files over 10 MB or 30 pages.
- License keys are checked in the browser, so a technical person could get around them.
- The score is a rule-based estimate. It is not the software any particular company uses.
