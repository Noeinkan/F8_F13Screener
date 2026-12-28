# Diary

What we have found out with this project: results, wrong assumptions, traps in the data. What was built is in the
[CHANGELOG](../CHANGELOG.md). The index of all the projects' diaries is `docs/diary.md` in SearchForAlpha Lab (F2).

**Adding an entry:** at the end of any task that found something out, failures included. Newest at the bottom: date,
what was found with its figures, and a **So:** line. If it asks "does this pay?", it also gets a row in F2's
`docs/research/research-log.md`. This repository is public: no personal data, no credentials.

## What we know today (27 Dec 2026)

- **Copying these funds has not paid.** Five of six ways missed the bar, and the sixth failed its check (last entry).
- **A 13F is old news by design**: a quarter-end picture, public up to 45 days later. Nothing new for two months is normal.
- **The fund list was chosen by hand and partly in hindsight**, so any test on it will look better than reality.
- **Most wrong figures came from reading filings**, not from the funds: units, amendments, element names, wrong CIKs.

## Entries

### 24 Jul 2026: data that looks frozen usually is not
Filings are due about 15 May, 14 Aug, 14 Nov and 14 Feb. In late July the newest filing was from 15 May, and SEC had
nothing newer either. A refresh that ends in 15–20 seconds means "nothing new". **So:** suspect a fault only when the
date is older than the *last* deadline.

### 25 Jul 2026: a fund can be followed under the wrong number for years
The CIK is SEC's number for a filer. Two Sigma's belonged to another company that never filed a 13F, so the fund
was simply missing. Greenlight and Caxton had moved to a new filer. Arlington and Wintergreen had closed. **So:** check
that a CIK's *name* at SEC is the fund you mean. A wrong one shows as an absent fund, not as old data. Scion and
Aquamarine have stopped filing but may come back, so they stay.

### 12 Sep 2026: 318 filings had holdings but no values
The old web-page format says "(x$1000)" in the column header, and it was read as text. That was 35,086 rows, filed
from 2020 to 2025. **So:** fixed on the local copy. The same repair on the server (`backfill-values`, one worker) was
still to do then, and no later note confirms it: check it before trusting old values there.

### 12 Dec 2026: a small correction replaced a whole portfolio
Funds sometimes file an amendment with a few rows. It was taken as the full portfolio, so Farallon showed 2 positions
instead of 116. The live database held 189 amendments, none merged. **So:** the poller now stores quarter and form type
and merges them. A local copy without those fields still shows the error: check `select count(period_of_report) from filings`.

### 25 Dec 2026: share counts were missing because of one word
SEC calls the field `shrsOrPrnAmt`; the parser looked for `shrsOrPrn`. The tests had the same wrong name, so they
passed. **So:** test files must be copied from a real filing, not typed by hand.

### 27 Dec 2026: what the data can support as a test
Measured on the local copy: 1,513 filings from 56 funds up to 1 June 2026, with 47 to 52 funds in nearly every quarter
from February 2020. Before 2020 there are only one or two. The local copy has no quarter or form type at all; the
server's is larger and newer. **So:** tests run on the server's copy, and no result can reach back before 2020.

### 27 Dec 2026: does copying the funds beat the S&P 500?
Six ways of copying, fixed before seeing any return: the largest holdings, the most shared, the new ones, the
increased ones, those of the most patient funds, and those of recent winners. Bought only after the filing deadline,
costs included. Random picks from the same filings set the bar, because they share the hindsight in the fund list.
Five of the six missed the bar. Buying what funds had increased made +1.40% a month over the S&P 500 (t 3.21, bar 3),
but +0.79% without one fund that was listed once already famous. On the years kept aside to check it, it lost 0.33% a
month and did no better than random holdings.
**So:** No. Use the filings to find companies to study, not to copy. Rules in F2's `scripts/lab/copy_trades.py`,
full figures in F2's research log.
