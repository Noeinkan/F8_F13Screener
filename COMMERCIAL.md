# Commercial audit

## Description
F13 Screener watches SEC EDGAR for 13F-HR filings from about 60 tracked hedge funds, parses their holdings and sends quarter-over-quarter changes as Telegram alerts. A React + FastAPI dashboard adds fund analysis, consensus trends and holdings search.

## Problem and buyers
Problem: 13F filings are public but scattered across EDGAR index pages, with no ready push feed filtered to a chosen list of funds; tracking position changes means manual downloading and diffing (product.md, "Problem it Solves").
Who might pay: Not found in the docs — the product brief describes a single operator running it for themselves; it is not multi-tenant and has no login (product.md, "Target Users").

## Stage
production

## Customer demos
unknown — a public read-only demo behind an email gate exists at 13f.demos.noeinsolutions.com, but no record of who has seen it (docs/DEMO.md)

## Commercial evidence
level: 1
- Pain point described (product.md)
- Public demo with an email gate that can notify the owner of each visitor (docs/DEMO.md); no visitors or leads recorded in the docs

## Technical value
Robust EDGAR ingestion (submissions API plus Atom fallback, XML/HTML information tables), DuckDB holdings store, quarter-over-quarter diffs, and a stateless HMAC-gated public demo over a frozen snapshot.

## Sources
- product.md, docs/DEMO.md, CLAUDE.md, PROJECT_INDEX.md
