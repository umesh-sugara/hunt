# India-platform OSS search log — 2026-05-12

Tier-1 global repos don't cover Indian job platforms. This file logs the search itself
so it's auditable and not redone.

## Search queries

Run each at https://github.com/search?type=repositories and record the top result(s):

| Query | Top result (URL) | Stars | Last updated | Verdict |
|---|---|---|---|---|
| `naukri auto apply` | https://github.com/pnangare10/Naukri-Automation | 5 | 2026-04-27 | `note-only` |
| `naukri easy apply` | https://github.com/lordzohar/Naukri-autoapply-bot | 34 | 2023-03-03 | `note-only` |
| `naukri bot python` | https://github.com/GoliathReaper/JobSailor | 25 | 2024-06-23 | `note-only` |
| `naukri bot playwright` | https://github.com/ms-tech-geek/apply-naukri-bot | 1 | 2024-06-19 | `none` |
| `foundit auto apply` | https://github.com/RayeesYousufGenAi/multi-platform-job-apply-bot | 5 | 2026-03-15 | `note-only` |
| `monster india apply bot` | https://github.com/RayeesYousufGenAi/multi-platform-job-apply-bot | 5 | 2026-03-15 | `note-only` |
| `hirect auto apply` | *(no relevant result)* | — | — | `none` |
| `cutshort apply` | *(no relevant result — only URL-shortener forks)* | — | — | `none` |
| `instahyre apply` | https://github.com/MuskanJain99/Instahyre-auto-apply | 0 | 2025-02-05 | `note-only` |

Verdict values:
- `clone` — usable quality, permissive license, cloned to `vendor/india/<repo>/`
- `note-only` — exists but stale/unmaintained/restrictive-license; URL recorded, not cloned
- `none` — no usable result; build from scratch when we tackle this platform

### Verdict rationale per row

- **naukri auto apply** — pnangare10/Naukri-Automation: 5 stars, no license declared; well below clone bar.
- **naukri easy apply** — lordzohar/Naukri-autoapply-bot: 34 stars (below 50) and last pushed 2023-03-03 (stale ~3y); no license.
- **naukri bot python** — GoliathReaper/JobSailor: 25 stars, no license, last pushed 2024-06-23. Best Python Selenium option but fails star and license bars.
- **naukri bot playwright** — No dedicated Playwright-based Naukri repo found; ms-tech-geek/apply-naukri-bot (Puppeteer/Cypress, 1 star, no license) is the closest non-match. Verdict `none` for Playwright specifically.
- **foundit auto apply** — RayeesYousufGenAi/multi-platform-job-apply-bot: MIT-licensed, active (2026-03-15), but only 5 stars — well below clone bar.
- **monster india apply bot** — Same repo as foundit row; Monster India = Foundit.
- **hirect auto apply** — No GitHub result targeting Hirect specifically. Hirect is chat/recruiter-initiated; automation surface is minimal.
- **cutshort apply** — Search returns unrelated "cutshort" (URL shortener) repos and generic job-bot results. No Cutshort.io apply bot exists on GitHub.
- **instahyre apply** — MuskanJain99/Instahyre-auto-apply: 0 stars, no license, pushed 2025-02-05. Only known Instahyre-specific repo; does not meet clone bar.

## Per-platform decision

| Platform | Decision | Reason |
|---|---|---|
| Naukri | `note-only` | Best option: GoliathReaper/JobSailor (25★, Python+Selenium+Gemini, MIT-absent, 2024-06). No repo clears 50★ + license bar; build from scratch using JobSailor as reference. |
| Foundit | `note-only` | RayeesYousufGenAi/multi-platform-job-apply-bot covers Foundit (MIT, active 2026-03) but only 5★. No standalone Foundit-only repo; use multi-platform as reference, not clone. |
| Cutshort | `none` | No Cutshort.io apply-bot on GitHub at all; build from scratch. |
| Instahyre | `note-only` | MuskanJain99/Instahyre-auto-apply exists (Selenium, 2025-02) but 0★, no license. Exists as reference only; not cloned. |
| Hirect | `none` | No OSS bot found; Hirect is chat-first (recruiter initiates), so traditional apply-bot pattern does not apply. Build custom if needed. |
