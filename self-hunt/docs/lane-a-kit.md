# Lane A kit: first ₹1k from warm contacts (week of 2026-11-06)

Umesh sends every message himself, from his own WhatsApp. The agent never messages anyone. Plan and rules: `docs/find-work-plan.md`, `qa/gates/ethics.md`.

## 1. Pick 20 contacts (10 minutes)
Pick people who run something or work in an office that lives on Excel or Google Sheets: shop owners, CA/accounting friends, clinics, small businesses (not coaching or edtech), real-estate agents, HR/ops friends, startup founders.
Skip: Vidysea people, anyone in edtech, students.

Keep the tracker in a private note or sheet outside this repo, because client names are client data (E6):

| # | Name | What they do | Sent (date) | Reply | Job | Price ₹ | Paid | Referral asked |
|---|---|---|---|---|---|---|---|---|

## 2. The message (pick one, personalise the first line)
Each message is 45 words or fewer (outreach-brevity rule).

**Hinglish**
> Hi <name>! Side mein chhote data/automation kaam le raha hoon: messy Excel/Sheet saaf karna, duplicates hatana, website list se contact sheet banana, ya repeat kaam automate karna. ₹500–1,500, 1–2 din mein. Koi aisa kaam pending hai?

**English**
> Hi <name>, I'm taking small data jobs on the side: cleaning messy Excel/Sheets, removing duplicates, turning a website list into a sheet, or automating a repeat task. ₹500–1,500, done in 1–2 days. Anything like that pending?

**Follow-up after 2 days with no reply (send only once)**
> Koi bhi chhota sheet/data kaam ho toh bata dena, ya kisi aur ko zarurat ho toh refer kar dena 🙏

## 3. Menu and prices
| Job | What they send | What they get | Price ₹ |
|---|---|---|---|
| Sheet clean-up | Excel/CSV with messy data | Clean sheet: fixed formats, trimmed, standardised names/phones/dates | 500–800 |
| Dedupe | List with repeats | Deduped sheet plus a "merged rows" tab showing what was combined | 500–1,000 |
| Website list → sheet | Public directory/website URLs | Sheet of business name, phone, address, site (public business info only, no personal data, no login pages) | 800–1,500 |
| Small automation | "Every week I do X by hand" | Script or Google Sheets formula/Apps Script that does it, plus a 5-line how-to | 1,000–1,500 |
| Monthly report | Raw export | Summary sheet with a pivot/chart, reusable each month | 800–1,200 |

Rules:
- Quote a fixed price after seeing a sample.
- One revision round is included.
- Above ₹1,000, take 50% upfront by UPI. Below that, payment is on delivery.
- If they say it's urgent, keep the same price; don't over-promise time.

## 4. Running a job (Umesh about 15 minutes per job)
1. The client sends the file. Umesh saves it in `D:/hunt-clients/<client>/` (outside every repo, never committed).
2. Umesh tells the agent: "job: <type>, file: <path>". The agent does the work there and writes `notes.md` (what changed, row counts before and after).
3. Umesh opens the output, spot-checks 10 rows and reads `notes.md`.
4. Umesh sends the file with this note:
   > Ho gaya ✅ <one line: e.g. 1,240 rows → 1,080 unique>. Kuch change chahiye toh bata dena. UPI: <id>
5. When paid, record it: `python -m selfhunt mark` (ledger), and add a row to the tracker.
6. Ask for a referral:
   > Thanks! Kisi aur ko aisa kaam ho toh mera number share kar dena 🙏

## 5. Honest lines (ethics)
- If asked "AI se karte ho?":
  > Haan, AI tools use karta hoon aur har file khud check karta hoon.
- Don't promise results the work can't control (sales, rankings).
- Client files stay on this laptop, are deleted 30 days after delivery, and are not uploaded to any outside service unless the client agrees.

## 6. Week-1 scoreboard
| Day | Messages | Replies | Jobs | ₹ earned |
|---|---|---|---|---|
| 1 | 20 | | | |
| 3 | follow-ups | | | |
| 7 | | | | target 1,000 |

If fewer than 2 replies come from 20 messages by day 3, send to 20 more contacts and swap the first line to name one concrete job ("tumhari shop ki customer list saaf kar doon?").
