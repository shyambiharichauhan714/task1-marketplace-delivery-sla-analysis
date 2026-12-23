# Task 1 — Marketplace Delivery Performance Analysis

**Question:** For orders delivered in **May 2026**, what is the **on-time delivery rate by courier**?

**Metric:** `actual_transit_days = delivered_at - shipped_at` (calendar days). An order is **On Time** when `actual_transit_days <= promised_days`, otherwise **Late**.

---

## Result — courier-level summary

| courier | eligible_orders | on_time_orders | on_time_rate |
|---|---:|---:|---:|
| Blue Dart | 1 | 1 | 1.00 |
| FastBee | 1 | 1 | 1.00 |
| ShipQuick | 2 | 1 | 0.50 |

**Overall May 2026 on-time rate: 3 / 4 = 75%.**

Output dataframe: [`outputs/courier_summary.csv`](outputs/courier_summary.csv)

Executed notebook with outputs and inline charts: [`ML_TAKS_1.ipynb`](ML_TAKS_1.ipynb)

### Eligible orders

| order_id | courier | shipped_at | delivered_at | actual_transit_days | promised_days | delivery_status |
|---|---|---|---:|---:|---:|---|
| O1001 | ShipQuick | 2026-05-01 | 2026-05-03 | 2 | 2 | On Time |
| O1002 | ShipQuick | 2026-05-03 | 2026-05-07 | 4 | 3 | Late |
| O1003 | FastBee | 2026-05-05 | 2026-05-06 | 1 | 2 | On Time |
| O1006 | Blue Dart | 2026-05-11 | 2026-05-14 | 3 | 3 | On Time |

![On-time delivery rate by courier](outputs/charts/chart1_on_time_rate_by_courier.png)

---

## Charts & insights

### 1. Actual vs promised transit days

![Actual vs promised transit days by order](outputs/charts/chart2_actual_vs_promised_by_order.png)

### 2. Eligible order volume: on-time vs late

![Eligible order volume by courier](outputs/charts/chart3_volume_on_time_vs_late.png)

### 3. From raw file to eligible orders

![Cleaning funnel](outputs/charts/chart4_cleaning_funnel.png)

### Key insights

- **ShipQuick is the only courier with a late May delivery** — `O1002` took 4 days against a 3-day promise (1 day late), giving ShipQuick **50%** on-time. It also carries half of the eligible volume (2 of 4 orders).
- **Blue Dart and FastBee are at 100%**, but each has only **one** eligible order.
- **Sample size is very small (4 orders).** A single order moves a courier's rate by 50–100 percentage points, so these rates should not drive courier selection without more volume.
- **The biggest SLA breach sits outside the May window:** `O1004` (Blue Dart) took 26 days against a 4-day promise — **22 days late** — worth investigating separately.
- **Upstream data-quality fixes needed:** duplicate rows/order versions, inconsistent courier names (`shipquick`, `Fastbee`, `Bluedart`), `Bengaluru` vs `Bangalore`, mixed status casing, and a negative `promised_days`.
- `O1005` is Cancelled yet has a `shipped_at` date (2026-05-09) — another record worth auditing.

---

## Data cleaning & assumptions

Raw file: 10 rows, 13 columns. Dates were parsed from `DD-MM-YY` format.

| Step | Rows remaining | Detail |
|---|---:|---|
| Raw rows loaded | 10 | |
| Exact duplicate removed | 9 | `O1006` appeared twice, identical in every column. |
| Latest version per `order_id` kept | 8 | `O1002` had two versions; kept the row with the latest `updated_at` (`08-05-26`, Paid/Delivered). |
| Test order removed | 7 | `O1007` has `is_test_order = Yes` (value = 1). |
| Non-delivered removed | 6 | `O1005` is Cancelled with no `delivered_at`. |
| Delivered in May 2026 only | 5 | `O1004` was delivered `01-06-26` (June), outside scope. |
| Invalid `promised_days` removed | 4 | `O1008` has `promised_days = -2`; a negative SLA target is invalid. |

**Normalisation applied**

- Courier: `shipquick` → `ShipQuick`; `Fastbee`/`FastBee` → `FastBee`; `Blue Dart`/`Bluedart` → `Blue Dart`.
- City: `Bangalore` → `Bengaluru`.
- Statuses: title-cased (`pending` → `Pending`, `delivered` → `Delivered`).

**Assumptions / decisions**

1. **Scope filter is on `delivered_at`.** `O1001` was ordered 29-Apr but delivered 03-May, so it is included.
2. **Deduplicate before computing metrics.** Counting both `O1002` rows or both `O1006` rows would inflate courier volumes; for `O1002`, the most recent `updated_at` record is treated as current.
3. **`O1004` excluded from the May metric** because delivery happened in June. It is flagged above as a major operational SLA breach outside the reporting window.
   - Sensitivity: if included, Blue Dart becomes 1/2 = **50%** on-time (overall 3/5 = 60%).
4. **`O1008` excluded** because `promised_days = -2` is invalid (it was actually delivered in 2 days).
   - Sensitivity: if `-2` is corrected to `+2`, FastBee becomes 2/2 = **100%**; if taken literally as late, FastBee becomes 1/2 = **50%**.
5. Transit days are calendar-day differences per the task definition (not business days).

---

## Project structure

```
.
├── ML_TAKS_1.ipynb                            # executed notebook with dataframe + chart outputs
├── task1_delivery_sla_analysis.py             # end-to-end Python pipeline
├── data/
│   └── task1_marketplace_delivery_sla_raw.csv # raw input (as provided)
├── outputs/
│   ├── courier_summary.csv                    # final summary dataframe
│   ├── task1_cleaned_data.csv                 # cleaned dataset exported by notebook
│   ├── task1_courier_summary.csv              # summary exported by notebook
│   ├── cleaned_orders.csv                     # cleaned orders + metrics + eligibility
│   ├── excluded_orders.csv                    # excluded orders with reasons
│   ├── data_cleaning_funnel.csv               # row counts per cleaning step
│   └── charts/
│       ├── chart1_on_time_rate_by_courier.png
│       ├── chart2_actual_vs_promised_by_order.png
│       ├── chart3_volume_on_time_vs_late.png
│       ├── chart4_cleaning_funnel.png
│       └── dashboard_all_charts.png
├── requirements.txt
└── README.md
```

## How to run

```bash
pip install -r requirements.txt
python task1_delivery_sla_analysis.py
```

The script prints the data-quality audit, eligible orders and the courier summary dataframe to the console, opens a dashboard window showing all four charts (close it to finish), and regenerates all CSV and PNG outputs in `outputs/`.

Headless run (no chart window):

```bash
SHOW_CHARTS=0 python task1_delivery_sla_analysis.py   # macOS/Linux
$env:SHOW_CHARTS="0"; python task1_delivery_sla_analysis.py  # Windows PowerShell
```
