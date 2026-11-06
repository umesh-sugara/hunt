# Lens: india-tax (India tax, GST and FEMA for a salaried resident earning foreign freelance income, 2026)

## Mandate
Verify what an Indian resident salaried engineer must do on tax, GST and FEMA to receive USD from foreign clients in FY 2026-27, and which payment rail is cheapest and compliant.

Evidence note: quotes were pulled through a fetch-and-extract tool. Items marked (P) are the extractor's paraphrase, not verified verbatim. This is research, not tax or legal advice; a CA should confirm before first filing.

## Findings

1. **Presumptive scheme moved from s.44ADA to s.58 of the Income-tax Act 2025 (in force 1 Apr 2026).** FY 2025-26 income is still under 44ADA; from tax year 2026-27 s.58 governs. Confidence H. [1][2]
2. **Specified professions: deemed profit is 50% of gross receipts (or actual profit if higher).** Limit is INR 50 lakh gross receipts, or INR 75 lakh if cash receipts are 5% or less. Cheques that are not account payee count as cash. Confidence H on figures (two sources agree), M on section text because the official page fetch was partial. [1][2][3]
3. **Claiming lower than 50% triggers books plus audit.** If actual profit is claimed below the deemed figure and income exceeds the exemption limit, books and audit are required (s.58(3)). Confidence M. [2]
4. **Software/AI work fitting "technical consultancy" is not settled in what I could fetch.** Listed professions include "technical consultants" and engineering; software developers are not named. Confidence L. [4][5]
5. **Salary plus professional income can be filed together in ITR-4 (Sugam), if total income is up to INR 50 lakh and the person is resident and ordinarily resident.** The e-filing page lists salary/pension and 44ADA income together. Confidence H. [3]
6. **Advance tax: presumptive filers pay 100% by 15 March, with no quarterly instalments.** Late payment attracts s.234C interest at 1% per month. Under the new Act the section numbers changed. Confidence M. [4][5][6]
7. **GST registration is exempt for inter-state service suppliers up to INR 20 lakh aggregate turnover (INR 10 lakh in special-category states).** Export of services is treated as inter-state, so a small exporter need not register. Confidence M (notification text via a secondary host; the export-is-inter-state step is my reading of the sources). [7]
8. **Export of services is zero-rated only if all 5 conditions of IGST s.2(6) are met.** Export without paying IGST needs an LUT (Form RFD-11) renewed each financial year. Confidence H. [8]
9. **Registering voluntarily is needed to reclaim GST on business costs.** Even below INR 20 lakh turnover, register if you want refunds of input tax (software subscriptions, rent). For Umesh at INR 1-2L/month, costs are small, so this is optional. Confidence M. [8]
10. **FEMA export regulations were replaced from 1 Oct 2026 (FEMA 23(R)/2026-RB).** Services exporters file an EDF within 30 days of the month-end in which the invoice is raised. Services realisation period is 9 months from invoice date (12 months if invoiced or settled in INR), per a 22 Sep 2026 amendment. An older article says 15 months, which is superseded. Confidence H (RBI primary). [9][10]
11. **Small-remittance relief and individuals.** For non-individual exporters, giving payment information to the bank counts as EDF filing if the remittance is no more than INR 10 lakh. The RBI page also says resident individuals are deemed to have filed the EDF when they give payment information (P). Confidence M. [9]
12. **SOFTEX is replaced by the EDF; the P0802 code describes software consultancy not covered by SOFTEX.** Vendors say P0802 fits custom development/consulting for foreign clients. Because SOFTEX is gone, expect the bank or platform to apply a computer-services code; use whichever your rail's form offers. Confidence M. [10][11]
13. **Wise does not give Indian residents receiving account details.** Wise India says it does not offer account details in India yet. This matches the preliminary finding. Confidence H. [12]
14. **Payoneer: local USD receiving account, digital FIRA, but the cost is the conversion margin.** Withdrawal to an Indian bank has no fixed fee but a conversion margin; a vendor-reported range is 1-4%. There is a USD 29.95 fee if under USD 6,000 is received in 12 months. Digital FIRA is provided free. Confidence M (vendor and competitor pages disagree on the margin). [13][14][15]
15. **Skydo: flat USD 19 up to USD 2,000, USD 29 for 2,001-10,000, 0.3% above, zero FX markup; free instant FIRA; RBI PA-CB authorised.** This is the cheapest option for a typical USD 500-2,000 invoice. Settlement is within 24 hours. Confidence M (vendor marketing page; one search result shows a different 0.5% structure). [16]
16. **PayPal India is the most expensive rail: 4.40% fee plus a fixed fee, plus an FX markup (P).** Third-party estimates put the all-in cost at 6-9%. Use only if the client insists. Confidence M. [15]
17. **No statutory ban on moonlighting, but contracts and standing orders can forbid it, and firms do terminate.** "Indian laws do not expressly define the concept of dual employment"; employment contracts often bar "any other form of remunerative enterprise". A High Court upheld a termination for a second job (Gulbahar, 2016). Confidence M. [17]

## Income or risk implications for Umesh
- **INR 1L and 2L per month (12L and 24L a year) sit well inside the 50L/75L presumptive caps.** File ITR-4 with salary plus s.58 income; taxable professional income is 50% of receipts, with no expense bookkeeping. [1][2][3]
- **INR 10L per month (1.2 Cr a year) breaks the INR 75 lakh presumptive cap.** He would need actual books, a likely audit, a fuller ITR form and mandatory GST registration. INR 1 Cr per month is far beyond these simple routes. The caps apply to gross receipts, so the switch happens around INR 4-6L per month. [2][7]
- **Below INR 20 lakh a year he can skip GST registration entirely**; above it he must register, file an LUT each year, and report exports. Registering early is cheap insurance if USD invoices will grow. [7][8]
- **Cheapest compliant rail for small invoices: Skydo flat fee; Payoneer if the client is on a marketplace that pays to Payoneer; avoid PayPal; Wise is not an option.** Fees are quoted per invoice, so fewer, larger invoices cost less. [13][14][15][16]
- **Keep a FIRA/e-FIRA and invoice for every receipt and make sure the invoice wording, purpose code and bank record agree.** This is what supports zero-rated GST and clean EDF reporting. [8][9][11]
- **Employer risk is the biggest non-tax risk.** Check his Vidysea contract and policies for exclusivity or approval clauses before the first paid job; the project rules already keep Vidysea code, data and clients out. A firm can terminate over a breach even where no law bans moonlighting. [17]
- **Calendar:** pay advance tax in one go by 15 March and keep USD receipts in one bank account so the FY 2026-27 return is easy. [4][5][6]

## Unverified / open questions
- Official text of s.58 and the lock-in rule: only third-party copies were read; the incometaxindia.gov.in page gave partial text. One source says lock-in applies to the general-business row, not professionals; check.
- Whether software/AI freelancing counts as a "specified profession" under s.62(4) or must be taxed as business income. Ask a CA.
- Advance-tax threshold (INR 10,000 liability) and new-Act section numbers (reported as s.404/408): only search snippets; the official PDF returned 403.
- Schedule FA / foreign-asset reporting for a Payoneer USD receiving account, and whether it blocks ITR-4: no source found; the ITR-4 page does not state an exclusion.
- Whether the foreign client or platform withholds tax: IRS guidance suggests foreign-performed services are foreign-source, but I could not fetch the exact text. Collect a W-8BEN with the client and confirm.
- GST council or CBIC primary text for s.2(6), s.16, Rule 96A and Notification 10/2017-IT: only secondary hosts read. Also whether the LUT filing deadline is before the year starts (sources conflict).
- Payoneer exact current margin and per-withdrawal fee, Skydo receiving caps, PayPal official fee table: vendor pages only and mutually inconsistent.
- Moonlighting: no state-specific rule (Karnataka Shops Act, Standing Orders under the labour codes) found; need Umesh's own contract.
- Income-tax slab rates for FY 2026-27 and the effective tax at each income target: not researched.

## Sources
[1] T3 Section 58 of Income Tax Act 2025 (blog) - https://taxbymanish.blogspot.com/2026/02/section-58-of-income-tax-act-2025.html?m=0 (seen 2026-11-06) - "Profits are presumed at 50% of the gross receipts." and "₹75 Lakhs if the cash receipts are 5% or less."
[2] T3 Income-tax Act 2025 s.58 text (eztax) - https://eztax.in/income-tax-act-2025/section-58 (seen 2026-11-06) - "50% of the gross receipts or profit claimed to have been actually earned"; "does not exceed seventy-five lakh rupees"
[3] T1 File ITR-4 (Sugam), e-filing help - http://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/file-itr-4-sugam-online (seen 2026-11-06) - "Income not exceeding ₹50 Lakh during the FY"; "computed on a presumptive basis u/s 44AD, 44ADA or 44AE"; RNOR/NRI excluded
[4] T3 Section 44ADA (ClearTax) - https://cleartax.in/s/section-44ada (seen 2026-11-06) - "you must pay advance tax on or before March 15th if you have selected a presumptive taxation system" (P)
[5] T3 44ADA of Income Tax Act (Skydo) - https://skydo.com/blog/44ada-of-income-tax-act (seen 2026-11-06) - "you must pay 100% advance tax by 15 March of the year."
[6] T1 Provisions on payment of advance tax (Income Tax Dept tutorial PDF; fetch gave 403, read via search snippet only) - https://incometaxindia.gov.in/tutorials/31.%20provisions%20on%20pymt%20of%20adv.%20tax.pdf (seen 2026-11-06) - "liability for the year is Rs. 10,000 or more is liable to pay advance tax" (P, snippet)
[7] T3 Notification 10/2017-Integrated Tax (GSTZen) - https://gstzen.in/a/integrated-tax-notification-102017-seeks-to-exempt-persons-making-inter-state-supplies-of-taxable-services-from-registration-under-section-232.html (seen 2026-11-06) - "not exceeding an amount of twenty lakh rupees in a financial year"
[8] T3 Export of services under GST (Skydo) - https://www.skydo.com/blog/export-of-services-under-gst (seen 2026-11-06) - "All 5 must be met simultaneously to qualify."; "a declaration filed via Form GST RFD-11 on the GST portal."
[9] T1 RBI FEMA 23(R)/2026-RB Export and Import of Goods and Services Regulations 2026 - https://www.rbi.org.in/scripts/FS_Notification.aspx?Id=13277 (seen 2026-11-06) - "These regulations shall come into force from October 01, 2026."; "from the date of invoice in case of services."; "not more than ₹10 Lakh."
[10] T3 RBI releases FEMA 2026 export-import regulations (Legal500/Mondaq) - https://www.legal500.com/intelligence/india/international-law/rbi-releases-fema-2026-export-import-trade-regulations-what-businesses-need-to-know (seen 2026-11-06) - "file EDF for reporting export of services within 30 days."
[11] T3 P0802 purpose code guide (Skydo) - https://www.skydo.com/blog/p0802-purpose-code-guide (seen 2026-11-06) - "It applies specifically to software services not covered under a SOFTEX filing"
[12] T1 Wise India, receive money - https://wise.com/in/receive-money (seen 2026-11-06) - "We don't offer Account details in India yet"
[13] T1 Payoneer India, payment solutions for freelancers (vendor) - https://www.payoneer.com/en-in/resources/business/payment-solutions-for-freelancers-india/ (seen 2026-11-06) - "Withdrawals to an Indian bank account generally do not have a fixed fee, but a currency conversion margin is applied."
[14] T3 Payoneer fees India guide (Skydo, competitor) - https://www.skydo.com/blog/payoneer-fees-india-guide (seen 2026-11-06) - "$29.95 if under $6,000 received in any 12 consecutive months."; "1-4% convert-and-withdraw fee"
[15] T2 Payoneer vs PayPal (Wise, competitor) - https://wise.com/in/blog/payoneer-vs-paypal (seen 2026-11-06) - "4.40% fee on the transaction, plus a fixed fee" (P)
[16] T1 Skydo receive international payments in India (vendor) - https://www.skydo.com/receive-international-payments-in-india (seen 2026-11-06) - "Flat $19 (up to $2,000), $29 ($2,001–$10,000), 0.3% (above $10,000), zero FX markup."
[17] T3 Moonlighting - black, white or blue (Legal500/Mondaq) - https://www.legal500.com/intelligence/india/employment-and-hr/moonlighting-%E2%80%93-black-white-or-blue (seen 2026-11-06) - "The Indian laws do not expressly define the concept of dual employment"
