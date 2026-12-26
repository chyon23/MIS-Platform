# Business MIS models

One platform, many kinds of business. Each kind gets a ready **MIS model**: the reports its branches send, the
checks on them, the masters it needs, its KPIs and the reports management receives. A company picks its model in
Setup (more than one for a group with several businesses); everything else (intake, validation, status board,
approval, audit) is the same engine for all.

This is the MIS layer over the client's own books (Tally, Excel, their ERP). It does not record transactions.
Decided 2026-12-24. No real client data exists yet: field lists follow common industry practice (sources at the end)
and will be adjusted after the first pilots, not before.

## Architecture

```mermaid
flowchart LR
    subgraph Intake["Intake (same for every model)"]
        U[Platform upload]
        E[Email]
        W["WhatsApp (later: needs Meta account)"]
    end
    U --> V
    E --> V
    W -.-> V
    M[(Business model<br/>report types, checks,<br/>masters, KPIs, reports)] -->|applied once in Setup| V
    V["Format memory + validation<br/>(rejects with row numbers)"] -->|accepted| D[(Clean data per branch and day)]
    V -->|rejected| R[Back to sender]
    D --> B[Status board: who has not sent]
    D --> K[KPIs and alerts]
    D --> S[Daily reports: flash, stock, summary]
    S --> A[Second person approves]
    A --> O[Email / WhatsApp to management]
    D --> F[Power BI / Excel feed]
```

## What a model contains

| Part | Meaning |
|---|---|
| Report types | What each branch sends daily: fields, required, min, key (duplicates), cross-checks, cut-off |
| Masters | Product list (SKUs) and/or monthly targets, uploaded from Excel |
| KPIs | Computed only from accepted files; missing is never 0 |
| Reports | Which daily reports apply: sales flash (target vs actual), stock position, daily summary |
| Reconciliation | Where two reports must agree (e.g. cash sales vs bank deposits) |

KPI calculations available: sum, count, average, **ratio (%)** = sum(a) / sum(b) × 100, **per** = sum(a) / sum(b)
(e.g. average bill), and month-to-date target achievement.

## The four models

### 1. Retail chain / supershop (`retail`)

| Report type | Sent by | Cut-off | Fields | Checks |
|---|---|---|---|---|
| `store_day` Daily store closing (Z-report) | each store | 10:00 next day | bills, net_sales, discount, returns, cash, card, mfs (bKash/Nagad) | cash + card + mfs = net_sales (warn) |
| `stock` Closing stock | each store | 23:00 | sku (must be in the product list), qty | duplicate sku |
| `bank` Bank deposits | head office (pick in Setup) | 18:00 | branch, ref, amount | |
| `pos_lines` POS sales lines (optional) | stores picked in Setup | 23:30 | bill_no, line_no, sku, qty, price, amount | bill_no + line_no not repeated; qty × price = amount (warn); unknown SKU (warn) |

Masters: products, monthly targets. KPIs: net sales, bills, average bill (per), return % and discount % (ratio),
MTD target achievement; from POS lines: net sales (returns already subtracted), bills (distinct bill numbers),
average bill (sales ÷ distinct bills), returned amount (negative lines). Reports: sales flash on net sales, stock
position, daily summary (store closing and POS lines). Reconciliation: store cash vs bank deposits.

POS lines: the same item twice on one bill is normal (scanned twice), so only a repeated bill + line number counts as
a duplicate, and without a line number that check is off. A return is a line with negative qty and negative amount;
a sign mix-up (qty -1, amount +140) breaks qty × price = amount and is flagged.

### 2. FMCG distributor (`distributor`)

| Report type | Sent by | Cut-off | Fields | Checks |
|---|---|---|---|---|
| `dsr_sales` DSR daily sales | each depot | 21:00 | dsr, route, visits, orders, lines, amount, returns | orders ≤ visits, orders ≤ lines (warn); duplicate dsr |
| `collections` Daily collections | each depot | 21:00 | party, invoice_no, amount, mode | |
| `order_memo` Shop order memos (optional, usually sent as a photo) | depots picked in Setup | 21:00 | memo_no, line_no, dsr, party, sku, qty, rate, amount, memo_total | qty × rate = amount (warn); a memo's lines add up to its written total (warn); memo number already sent in the last 90 days (warn); SKU check (warn); duplicate memo + line |
| `stock` Depot closing stock | each depot | 23:00 | sku, qty | duplicate sku |

Masters: products, monthly targets. KPIs: sales, strike rate (orders ÷ visits %), lines per call (per), return %,
collections, MTD target achievement. Reports: sales flash, stock position, daily summary.

### 3. Garments factory (`garments`)

| Report type | Sent by | Cut-off | Fields | Checks |
|---|---|---|---|---|
| `production` Daily production | each unit | 11:00 next day | line, style, target_qty, produced_qty, checked_qty, defects, rejected_qty, operators | rejected ≤ produced (block), checked ≤ produced (warn); duplicate line+style |
| `headcount` Daily headcount | each unit | 11:00 | department, on_roll, present, absent, leave, late (totals only, no names or IDs) | present + absent + leave = on_roll, late ≤ present (warn) |

KPIs: production vs target %, DHU (defects ÷ checked × 100), rejection %, pieces produced, attendance %, people
absent. Reports: daily summary for each. Line efficiency from SAM is left out until a pilot factory shows its SAM data.

### 4. Restaurant chain (`restaurant`)

| Report type | Sent by | Cut-off | Fields | Checks |
|---|---|---|---|---|
| `outlet_day` Daily outlet closing | each outlet | 11:00 next day | bills, covers, net_sales, discount, food_cost, wastage | |

Masters: monthly targets. KPIs: net sales, average check (per bill), covers, food cost % (food cost ÷ net sales),
wastage % (wastage ÷ food cost), MTD target achievement. Reports: sales flash, daily summary.

## Rules for adding a model later

Only from a real need (a pilot or a paying customer), with their real files. Reuse report types where the fields are
the same (`stock`). KPI codes carry the model's prefix so two models never collide in one company.

## Out of scope for now

Full ERP features (vouchers, invoices, payroll), person-level attendance, coaching/student data (sensitive
personal data, needs counsel first), WhatsApp intake until a Meta Business account exists.

## Sources (industry practice; vendor material, indicative)

- Retail KPIs: [Shopify retail metrics](https://www.shopify.com/blog/retail-metrics), [Lightspeed retail KPIs](https://www.lightspeedhq.com/blog/retail-kpi/)
- Distributor KPIs: [MAssist FMCG KPIs](https://blog.massistcrm.com/10-kpis-every-fmcg-sales-manager-must-track-with-benchmarks), [BeatRoute DMS guide](https://beatroute.io/blog/distributor-management-system-guide-for-fmcg-companies)
- Garments: [Online Clothing Study: production reports](https://onlineclothingstudy.com/?p=10736), [Textile Learner: KPIs](https://textilelearner.net/?p=13581)
- Restaurants: [Toast flash report](https://pos.toasttab.com/blog/on-the-line/restaurant-flash-report), [Restaurant365 metrics](https://restaurant365.com/blog/12-important-restaurant-operational-metrics-you-may-not-be-tracking/)
