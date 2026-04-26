# Q&A — Cashflo NLP-to-SQL Engine

Questions sourced from `input_qs.txt`. Each block shows the exact terminal output.

---

## Q1. How many invoices were raised in the last 6 months?

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : How many invoices were raised in the last 6 months?              │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT COUNT(i.id) AS number_of_invoices                                   │
│   FROM invoices AS i                                                         │
│   WHERE i.invoice_date >= date('now', '-6 months');                          │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (1 row)                                                              │
│ number_of_invoices                                                           │
│ ──────────────────                                                           │
│ 32                                                                           │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query counts the total number of invoices from the `invoices` table wh│
│ ere the `invoice_date` is within the last 6 months from the current date.    │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: MISS | gemini-2.5-pro | 0ms]                                         │
└──────────────────────────────────────────────────────────────────────────────┘
```
---

## Q2. List all vendors on the watchlist.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : List all vendors on the watchlist.                               │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT v.name, v.gstin, v.pan, v.rating, v.onboarded_date                  │
│   FROM vendors AS v                                                          │
│   WHERE v.is_watchlist = 1                                                   │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (2 rows)                                                             │
│ name              │ gstin          │ pan       │ rating   │ onboarded_date   │
│ ──────────────────────────────────────────────────────────────────────────   │
│ NovaChem Supplies │ 06AGPG6937A1Z5 │ AGPG6937A │ A        │ 2023-04-21       │
│ MegaTrade Exports │ 06ALPE1482F1Z2 │ ALPE1482F │ D        │ 2023-04-30       │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query retrieves a list of all vendors who are marked as being on the w│
│ atchlist. It filters the `vendors` table for records where the `is_watchlist`│
│  flag is set to 1, and returns key details for each of these vendors.        │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 0ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q3. Which vendors have overdue invoices greater than INR 1,00,000?

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : Which vendors have overdue invoices greater than INR 1,00,000?   │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT v.name                                                              │
│   FROM vendors AS v                                                          │
│   JOIN invoices AS i ON v.id = i.vendor_id                                   │
│   WHERE i.status IN ('approved', 'validated', 'received') AND i.due_date < da│
│ te('now')                                                                    │
│   GROUP BY v.name                                                            │
│   HAVING SUM(i.grand_total) > 100000                                         │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (15 rows)                                                            │
│ name                                                                         │
│ ─────────────────────────                                                    │
│ Aegis Facility Management                                                    │
│ AlphaConsult Partners                                                        │
│ BrightStar IT Services                                                       │
│ CloudNet Infra                                                               │
│ DataPipe Analytics LLP                                                       │
│ GreenLogistics Transport                                                     │
│ MegaTrade Exports                                                            │
│ NovaChem Supplies                                                            │
│ OmniTech Hardware                                                            │
│ PrimePack Industries                                                         │
│ PrintMax Stationery                                                          │
│ RapidBuild Construction                                                      │
│ SafeGuard Security Servic                                                    │
│ TechServe Solutions Pvt L                                                    │
│ Zenith Office Supplies                                                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query retrieves the names of vendors who have a total overdue invoice │
│ amount exceeding INR 1,00,000. It first filters the invoices to find those th│
│ at are overdue (status is 'approved', 'validated', or 'received' and the due │
│ date is in the past). Then, it groups these invoices by vendor and calculates│
│  the sum of the 'grand_total' for each vendor. Finally, it filters these grou│
│ ps to include only those vendors whose total overdue amount is greater than 1│
│ 00,000.                                                                      │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 0ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q4. Show me all invoices for the Engineering department.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : Show me all invoices for the Engineering department.             │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT i.*                                                                 │
│   FROM invoices AS i                                                         │
│   JOIN purchase_orders AS po ON i.po_id = po.id                              │
│   JOIN departments AS d ON po.department_id = d.id                           │
│   WHERE d.name = 'Engineering'                                               │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (42 rows)                                                            │
│ id       │ invoice_number │ vendor_id │ company_id │ po_id    │ invoice_date │
│ │ due_date   │ total_taxable_amount │ total_tax  │ grand_total │ currency │ s│
│ tatus         │ deviation_type        │ deviation_details         │ approved_│
│ by        │ approval_date │ created_at                                       │
│ ─────────────────────────────────────────────────────────────────────────────│
│ ─────────────────────────────────────────────────────────────────────────────│
│ ─────────────────────────────────────────────────────────────────────────────│
│ ───────────────────────────────────────────────                              │
│ 2        │ INV-03-00002   │ 3         │ 1          │ 2        │ 2025-05-29   │
│ │ 2025-06-28 │ 748829.45            │ 134789.3   │ 883618.75   │ INR      │ v│
│ alidated      │ NULL                  │ NULL                      │ NULL     │
│           │ NULL          │ 2025-05-29 00:00:00                              │
│ 3        │ INV-03-00003   │ 3         │ 1          │ 2        │ 2025-06-17   │
│ │ 2025-08-01 │ 418778.81            │ 75380.19   │ 494159      │ INR      │ a│
│ pproved       │ NULL                  │ NULL                      │ Departmen│
│ t Head    │ 2025-06-19    │ 2025-06-17 00:00:00                              │
│ 11       │ INV-05-00011   │ 5         │ 1          │ 8        │ 2025-07-31   │
│ │ 2025-09-29 │ 452775.2             │ 81499.54   │ 534274.74   │ INR      │ p│
│ aid           │ NULL                  │ NULL                      │ Departmen│
│ t Head    │ 2025-08-02    │ 2025-07-31 00:00:00                              │
│ 12       │ INV-05-00012   │ 5         │ 1          │ 9        │ 2025-11-27   │
│ │ 2026-01-26 │ 757168.22            │ 136290.28  │ 893458.5    │ INR      │ v│
│ alidated      │ NULL                  │ NULL                      │ NULL     │
│           │ NULL          │ 2025-11-27 00:00:00                              │
│ 13       │ INV-05-00013   │ 5         │ 1          │ 9        │ 2025-11-01   │
│ │ 2025-11-16 │ 416417.58            │ 74955.16   │ 491372.74   │ INR      │ v│
│ alidated      │ NULL                  │ NULL                      │ NULL     │
│           │ NULL          │ 2025-11-01 00:00:00                              │
│ 14       │ INV-11-00014   │ 11        │ 1          │ 10       │ 2025-10-25   │
│ │ 2025-11-09 │ 6297246.38           │ 1133504.35 │ 7430750.73  │ INR      │ a│
│ pproved       │ NULL                  │ NULL                      │ CFO      │
│           │ 2025-10-28    │ 2025-10-25 00:00:00                              │
│ 19       │ INV-14-00019   │ 14        │ 2          │ 14       │ 2025-05-23   │
│ │ 2025-06-07 │ 69703.47             │ 12546.62   │ 82250.09    │ INR      │ a│
│ pproved       │ NULL                  │ NULL                      │ System (A│
│ uto)      │ 2025-05-27    │ 2025-05-23 00:00:00                              │
│ 26       │ INV-06-00026   │ 6         │ 1          │ 20       │ 2025-08-18   │
│ │ 2025-09-02 │ 420340.69            │ 75661.32   │ 496002.01   │ INR      │ v│
│ alidated      │ Rate Mismatch         │ Unit rate on one or more  │ NULL     │
│           │ NULL          │ 2025-08-18 00:00:00                              │
│ 28       │ INV-09-00028   │ 9         │ 2          │ 22       │ 2025-07-06   │
│ │ 2025-08-05 │ 92006                │ 16561.08   │ 108567.08   │ INR      │ a│
│ pproved       │ NULL                  │ NULL                      │ Departmen│
│ t Head    │ 2025-07-11    │ 2025-07-06 00:00:00                              │
│ 29       │ INV-14-00029   │ 14        │ 2          │ 23       │ 2026-01-02   │
│ │ 2026-01-17 │ 782635.32            │ 140874.36  │ 923509.68   │ INR      │ o│
│ n_hold        │ Missing GRN           │ No GRN found for referenc │ NULL     │
│           │ NULL          │ 2026-01-02 00:00:00                              │
│ 30       │ INV-11-00030   │ 11        │ 2          │ 24       │ 2025-06-19   │
│ │ 2025-07-19 │ 6150819.25           │ 1107147.46 │ 7257966.71  │ INR      │ a│
│ pproved       │ NULL                  │ NULL                      │ CFO      │
│           │ 2025-06-20    │ 2025-06-19 00:00:00                              │
│ 31       │ INV-11-00031   │ 11        │ 2          │ 24       │ 2025-05-12   │
│ │ 2025-06-11 │ 2790552.6            │ 502299.47  │ 3292852.07  │ INR      │ p│
│ aid           │ NULL                  │ NULL                      │ Finance C│
│ ontroller │ 2025-05-14    │ 2025-05-12 00:00:00                              │
│ 32       │ INV-09-00032   │ 9         │ 1          │ 25       │ 2025-10-17   │
│ │ 2025-12-16 │ 7694625.8            │ 1385032.64 │ 9079658.44  │ INR      │ p│
│ aid           │ NULL                  │ NULL                      │ CFO      │
│           │ 2025-10-18    │ 2025-10-17 00:00:00                              │
│ 33       │ INV-12-00033   │ 12        │ 1          │ 26       │ 2025-08-13   │
│ │ 2025-10-12 │ 124834.9             │ 22470.28   │ 147305.18   │ INR      │ a│
│ pproved       │ NULL                  │ NULL                      │ Departmen│
│ t Head    │ 2025-08-15    │ 2025-08-13 00:00:00                              │
│ 34       │ INV-07-00034   │ 7         │ 1          │ 27       │ 2025-12-30   │
│ │ 2026-02-28 │ 4340.58              │ 781.3      │ 5121.88     │ INR      │ p│
│ artially_paid │ NULL                  │ NULL                      │ System (A│
│ uto)      │ 2026-01-03    │ 2025-12-30 00:00:00                              │
│ 41       │ INV-10-00041   │ 10        │ 1          │ 32       │ 2025-05-31   │
│ │ 2025-07-15 │ 1745981              │ 314276.58  │ 2060257.58  │ INR      │ p│
│ artially_paid │ NULL                  │ NULL                      │ Finance C│
│ ontroller │ 2025-06-05    │ 2025-05-31 00:00:00                              │
│ 42       │ INV-10-00042   │ 10        │ 1          │ 32       │ 2025-06-06   │
│ │ 2025-06-21 │ 724799.18            │ 130463.85  │ 855263.03   │ INR      │ a│
│ pproved       │ NULL                  │ NULL                      │ Departmen│
│ t Head    │ 2025-06-11    │ 2025-06-06 00:00:00                              │
│ 43       │ INV-03-00043   │ 3         │ 1          │ 33       │ 2025-06-15   │
│ │ 2025-06-30 │ 6641015.82           │ 1195382.85 │ 7836398.67  │ INR      │ a│
│ pproved       │ NULL                  │ NULL                      │ CFO      │
│           │ 2025-06-19    │ 2025-06-15 00:00:00                              │
│ 44       │ INV-03-00044   │ 3         │ 1          │ 33       │ 2025-07-14   │
│ │ 2025-08-28 │ 2235422.88           │ 402376.12  │ 2637799     │ INR      │ p│
│ aid           │ NULL                  │ NULL                      │ Finance C│
│ ontroller │ 2025-07-15    │ 2025-07-14 00:00:00                              │
│ 46       │ INV-01-00046   │ 1         │ 1          │ 35       │ 2025-07-29   │
│ │ 2025-08-13 │ 25905.57             │ 4663       │ 30568.57    │ INR      │ p│
│ aid           │ NULL                  │ NULL                      │ System (A│
│ uto)      │ 2025-08-02    │ 2025-07-29 00:00:00                              │
│   ... and 22 more rows                                                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query retrieves all columns for invoices that are linked to the 'Engin│
│ eering' department. It achieves this by joining the `invoices` table with `pu│
│ rchase_orders` on the PO ID, and then joining the result with the `department│
│ s` table on the department ID to filter for the specified department name.   │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 0ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q5. What is the total outstanding amount across all vendors?

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : What is the total outstanding amount across all vendors?         │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT SUM(i.grand_total) AS total_outstanding_amount                      │
│   FROM invoices AS i                                                         │
│   WHERE i.status IN ('approved', 'validated', 'received')                    │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (1 row)                                                              │
│ total_outstanding_amount                                                     │
│ ────────────────────────                                                     │
│ 94144751.24                                                                  │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query calculates the total outstanding amount by summing the `grand_to│
│ tal` of all invoices that have a status of 'approved', 'validated', or 'recei│
│ ved'. These statuses indicate that the invoice is considered a liability but │
│ has not yet been paid.                                                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 0ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q6. Which product has the highest total invoiced value?

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : Which product has the highest total invoiced value?              │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT p.name, SUM(ili.total_amount) AS total_invoiced_value               │
│   FROM invoice_line_items AS ili                                             │
│   JOIN products AS p ON ili.product_id = p.id                                │
│   GROUP BY p.name                                                            │
│   ORDER BY total_invoiced_value DESC                                         │
│   LIMIT 1                                                                    │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (1 row)                                                              │
│ name                      │ total_invoiced_value                             │
│ ────────────────────────────────────────────────                             │
│ Security Services - Month │ 58917731.41                                      │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query calculates the total invoiced value for each product by summing │
│ the `total_amount` from all line items associated with it. It joins the `invo│
│ ice_line_items` table with the `products` table to get the product name, grou│
│ ps the results by product, orders them in descending order of the total value│
│ , and returns the top product.                                               │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 1ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q7. Rank vendors by total invoice value.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : Rank vendors by total invoice value.                             │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   WITH VendorTotals AS (                                                     │
│     SELECT                                                                   │
│       v.name AS vendor_name,                                                 │
│       SUM(i.grand_total) AS total_invoice_value                              │
│     FROM invoices AS i                                                       │
│     JOIN vendors AS v                                                        │
│       ON i.vendor_id = v.id                                                  │
│     GROUP BY                                                                 │
│       v.name                                                                 │
│   )                                                                          │
│   SELECT                                                                     │
│     RANK() OVER (ORDER BY vt.total_invoice_value DESC) AS vendor_rank,       │
│     vt.vendor_name,                                                          │
│     vt.total_invoice_value                                                   │
│   FROM VendorTotals AS vt                                                    │
│   ORDER BY                                                                   │
│     vendor_rank;                                                             │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (15 rows)                                                            │
│ vendor_rank │ vendor_name               │ total_invoice_value                │
│ ─────────────────────────────────────────────────────────────                │
│ 1           │ AlphaConsult Partners     │ 35702708.36                        │
│ 2           │ RapidBuild Construction   │ 33756478.36                        │
│ 3           │ DataPipe Analytics LLP    │ 24020168.13                        │
│ 4           │ NovaChem Supplies         │ 23052665.11                        │
│ 5           │ SafeGuard Security Servic │ 17674307.11                        │
│ 6           │ PrintMax Stationery       │ 16916259.73                        │
│ 7           │ OmniTech Hardware         │ 16721752.68                        │
│ 8           │ PrimePack Industries      │ 13645508.52                        │
│ 9           │ TechServe Solutions Pvt L │ 13598768.25                        │
│ 10          │ GreenLogistics Transport  │ 8514071.57                         │
│ 11          │ BrightStar IT Services    │ 7991659.57                         │
│ 12          │ Zenith Office Supplies    │ 6510901.62                         │
│ 13          │ Aegis Facility Management │ 6009316.13                         │
│ 14          │ CloudNet Infra            │ 3973623.15                         │
│ 15          │ MegaTrade Exports         │ 2504127.4899999998                 │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query first calculates the sum of the `grand_total` for each vendor fr│
│ om the `invoices` table. It then uses the `RANK()` window function to assign │
│ a rank to each vendor based on their total invoice value in descending order.│
│  The final output includes the vendor's rank, name, and their total invoiced │
│ amount.                                                                      │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 0ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q8. For each vendor, show the running total of payments received.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : For each vendor, show the running total of payments received.    │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   WITH VendorPayments AS (SELECT v.name AS vendor_name, p.payment_date, p.amo│
│ unt                                                                          │
│   FROM payments AS p                                                         │
│   JOIN invoices AS i ON p.invoice_id = i.id                                  │
│   JOIN vendors AS v ON i.vendor_id = v.id) SELECT vp.vendor_name, vp.payment_│
│ date, vp.amount, SUM(vp.amount) OVER (PARTITION BY vp.vendor_name            │
│   ORDER BY vp.payment_date) AS running_total_payments                        │
│   FROM VendorPayments AS vp                                                  │
│   ORDER BY vp.vendor_name, vp.payment_date                                   │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (38 rows)                                                            │
│ vendor_name               │ payment_date │ amount     │ running_total_payment│
│ s                                                                            │
│ ─────────────────────────────────────────────────────────────────────────────│
│ ─                                                                            │
│ AlphaConsult Partners     │ 2025-06-20   │ 3292852.07 │ 4550728.92           │
│                                                                              │
│ AlphaConsult Partners     │ 2025-06-20   │ 1257876.85 │ 4550728.92           │
│                                                                              │
│ AlphaConsult Partners     │ 2025-09-18   │ 2139092.18 │ 6689821.1            │
│                                                                              │
│ AlphaConsult Partners     │ 2025-09-21   │ 4548326.25 │ 11238147.35          │
│                                                                              │
│ AlphaConsult Partners     │ 2025-10-04   │ 1287747.45 │ 12525894.8           │
│                                                                              │
│ AlphaConsult Partners     │ 2025-12-24   │ 268264.8   │ 12794159.6           │
│                                                                              │
│ AlphaConsult Partners     │ 2026-02-03   │ 7041127.97 │ 19835287.57          │
│                                                                              │
│ BrightStar IT Services    │ 2025-08-30   │ 1153491.76 │ 1153491.76           │
│                                                                              │
│ CloudNet Infra            │ 2025-07-26   │ 2582262.12 │ 2582262.12           │
│                                                                              │
│ DataPipe Analytics LLP    │ 2025-06-28   │ 7201090.13 │ 7201090.13           │
│                                                                              │
│ DataPipe Analytics LLP    │ 2025-09-11   │ 534274.74  │ 7735364.87           │
│                                                                              │
│ DataPipe Analytics LLP    │ 2026-01-05   │ 5936537.19 │ 13671902.06          │
│                                                                              │
│ DataPipe Analytics LLP    │ 2026-04-16   │ 1569393.41 │ 15241295.47          │
│                                                                              │
│ GreenLogistics Transport  │ 2025-06-12   │ 2606373.07 │ 2606373.07           │
│                                                                              │
│ MegaTrade Exports         │ 2025-08-05   │ 1110278.74 │ 1110278.74           │
│                                                                              │
│ MegaTrade Exports         │ 2025-09-13   │ 888510.59  │ 1998789.33           │
│                                                                              │
│ MegaTrade Exports         │ 2025-10-25   │ 97759.2    │ 2096548.53           │
│                                                                              │
│ MegaTrade Exports         │ 2025-11-15   │ 260273.78  │ 2356822.31           │
│                                                                              │
│ NovaChem Supplies         │ 2025-12-10   │ 7381760.17 │ 7381760.17           │
│                                                                              │
│ NovaChem Supplies         │ 2026-01-29   │ 3429.98    │ 7385190.15           │
│                                                                              │
│   ... and 18 more rows                                                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query calculates the running total of payments for each vendor. It fir│
│ st joins the `payments`, `invoices`, and `vendors` tables. Then, using a wind│
│ ow function, it computes the cumulative sum of payment amounts for each vendo│
│ r, ordered by the payment date to create a running total.                    │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 0ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q9. Show each invoice alongside the previous invoice amount for the same vendor.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : Show each invoice alongside the previous invoice amount for the s│
│ ame vendor.                                                                  │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   WITH InvoiceLag AS (SELECT i.id AS invoice_id, i.invoice_number, i.invoice_│
│ date, i.grand_total, v.name AS vendor_name, LAG(i.grand_total, 1, 0) OVER (PA│
│ RTITION BY i.vendor_id                                                       │
│   ORDER BY i.invoice_date, i.id) AS previous_invoice_amount                  │
│   FROM invoices i                                                            │
│   JOIN vendors v ON i.vendor_id = v.id) SELECT il.vendor_name, il.invoice_num│
│ ber, il.invoice_date, il.grand_total, il.previous_invoice_amount             │
│   FROM InvoiceLag il                                                         │
│   ORDER BY il.vendor_name, il.invoice_date, il.invoice_id;                   │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (101 rows)                                                           │
│ vendor_name               │ invoice_number │ invoice_date │ grand_total │ pre│
│ vious_invoice_amount                                                         │
│ ─────────────────────────────────────────────────────────────────────────────│
│ ────────────────────                                                         │
│ Aegis Facility Management │ INV-06-00026   │ 2025-08-18   │ 496002.01   │ 0  │
│                                                                              │
│ Aegis Facility Management │ INV-06-00076   │ 2025-10-20   │ 3815241.8   │ 496│
│ 002.01                                                                       │
│ Aegis Facility Management │ INV-06-00077   │ 2025-11-01   │ 1698072.32  │ 381│
│ 5241.8                                                                       │
│ AlphaConsult Partners     │ INV-11-00036   │ 2025-04-28   │ 2029789.83  │ 0  │
│                                                                              │
│ AlphaConsult Partners     │ INV-11-00031   │ 2025-05-12   │ 3292852.07  │ 202│
│ 9789.83                                                                      │
│ AlphaConsult Partners     │ INV-11-00030   │ 2025-06-19   │ 7257966.71  │ 329│
│ 2852.07                                                                      │
│ AlphaConsult Partners     │ INV-11-00045   │ 2025-07-25   │ 4548326.25  │ 725│
│ 7966.71                                                                      │
│ AlphaConsult Partners     │ INV-11-00050   │ 2025-08-01   │ 2139092.18  │ 454│
│ 8326.25                                                                      │
│ AlphaConsult Partners     │ INV-11-00084   │ 2025-08-07   │ 1287747.45  │ 213│
│ 9092.18                                                                      │
│ AlphaConsult Partners     │ INV-11-00089   │ 2025-10-14   │ 444705.43   │ 128│
│ 7747.45                                                                      │
│ AlphaConsult Partners     │ INV-11-00014   │ 2025-10-25   │ 7430750.73  │ 444│
│ 705.43                                                                       │
│ AlphaConsult Partners     │ INV-11-00015   │ 2025-10-27   │ 11432.74    │ 743│
│ 0750.73                                                                      │
│ AlphaConsult Partners     │ INV-11-00090   │ 2025-10-28   │ 218917      │ 114│
│ 32.74                                                                        │
│ AlphaConsult Partners     │ INV-11-00023   │ 2025-12-28   │ 7041127.97  │ 218│
│ 917                                                                          │
│ BrightStar IT Services    │ INV-08-00064   │ 2025-07-15   │ 1153491.76  │ 0  │
│                                                                              │
│ BrightStar IT Services    │ INV-08-00001   │ 2025-09-04   │ 759994.51   │ 115│
│ 3491.76                                                                      │
│ BrightStar IT Services    │ INV-08-00020   │ 2025-11-30   │ 3161828.67  │ 759│
│ 994.51                                                                       │
│ BrightStar IT Services    │ INV-08-00091   │ 2025-12-23   │ 2916344.63  │ 316│
│ 1828.67                                                                      │
│ CloudNet Infra            │ INV-02-00025   │ 2025-06-11   │ 2582262.12  │ 0  │
│                                                                              │
│ CloudNet Infra            │ INV-02-00083   │ 2025-11-07   │ 883231.09   │ 258│
│ 2262.12                                                                      │
│   ... and 81 more rows                                                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query shows each invoice alongside the amount of the immediately prece│
│ ding invoice from the same vendor. It uses the LAG window function, partition│
│ ed by vendor and ordered by invoice date, to retrieve the 'previous' amount. │
│ If an invoice is the first one from a vendor, the previous amount is shown as│
│  0.                                                                          │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: MISS | gemini-2.5-pro | 1ms]                                         │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q10. What was our revenue last quarter?

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : What was our revenue last quarter?                               │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT CAST(SUM(p.amount) AS REAL) AS total_revenue                        │
│   FROM payments AS p                                                         │
│   WHERE p.payment_date >= date('now', '-3 months');                          │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (1 row)                                                              │
│ total_revenue                                                                │
│ ─────────────                                                                │
│ 26742314.56                                                                  │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   To calculate the total revenue for the last quarter, this query sums the `a│
│ mount` from the `payments` table. It filters for payments where the `payment_│
│ date` is within the last 3 months from the current date. I am interpreting 'r│
│ evenue' as 'total amount paid out'.                                          │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 0ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q11. Show me all unpaid bills.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : Show me all unpaid bills.                                        │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT i.invoice_number, i.invoice_date, i.due_date, v.name AS vendor_name,│
│  i.grand_total, i.status                                                     │
│   FROM invoices AS i                                                         │
│   JOIN vendors AS v ON i.vendor_id = v.id                                    │
│   WHERE i.status IN ('received', 'validated', 'approved', 'on_hold', 'partial│
│ ly_paid')                                                                    │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (71 rows)                                                            │
│ invoice_number │ invoice_date │ due_date   │ vendor_name               │ gran│
│ d_total │ status                                                             │
│ ─────────────────────────────────────────────────────────────────────────────│
│ ────────────────────────                                                     │
│ INV-08-00001   │ 2025-09-04   │ 2025-11-03 │ BrightStar IT Services    │ 7599│
│ 94.51   │ validated                                                          │
│ INV-03-00002   │ 2025-05-29   │ 2025-06-28 │ PrintMax Stationery       │ 8836│
│ 18.75   │ validated                                                          │
│ INV-03-00003   │ 2025-06-17   │ 2025-08-01 │ PrintMax Stationery       │ 4941│
│ 59      │ approved                                                           │
│ INV-09-00005   │ 2026-01-29   │ 2026-02-28 │ PrimePack Industries      │ 1342│
│ 455.26  │ partially_paid                                                     │
│ INV-07-00006   │ 2025-12-24   │ 2026-02-07 │ NovaChem Supplies         │ 3256│
│ 93.62   │ validated                                                          │
│ INV-03-00007   │ 2025-08-08   │ 2025-08-23 │ PrintMax Stationery       │ 1861│
│ 0.39    │ validated                                                          │
│ INV-15-00008   │ 2025-05-17   │ 2025-07-16 │ OmniTech Hardware         │ 1154│
│ 33.26   │ validated                                                          │
│ INV-01-00009   │ 2025-06-13   │ 2025-07-28 │ TechServe Solutions Pvt L │ 3544│
│ 16.66   │ received                                                           │
│ INV-01-00010   │ 2025-07-07   │ 2025-07-22 │ TechServe Solutions Pvt L │ 2176│
│ 11.82   │ on_hold                                                            │
│ INV-05-00012   │ 2025-11-27   │ 2026-01-26 │ DataPipe Analytics LLP    │ 8934│
│ 58.5    │ validated                                                          │
│ INV-05-00013   │ 2025-11-01   │ 2025-11-16 │ DataPipe Analytics LLP    │ 4913│
│ 72.74   │ validated                                                          │
│ INV-11-00014   │ 2025-10-25   │ 2025-11-09 │ AlphaConsult Partners     │ 7430│
│ 750.73  │ approved                                                           │
│ INV-11-00015   │ 2025-10-27   │ 2025-12-26 │ AlphaConsult Partners     │ 1143│
│ 2.74    │ approved                                                           │
│ INV-01-00016   │ 2025-07-28   │ 2025-09-26 │ TechServe Solutions Pvt L │ 2052│
│ 850.84  │ validated                                                          │
│ INV-14-00019   │ 2025-05-23   │ 2025-06-07 │ SafeGuard Security Servic │ 8225│
│ 0.09    │ approved                                                           │
│ INV-08-00020   │ 2025-11-30   │ 2025-12-15 │ BrightStar IT Services    │ 3161│
│ 828.67  │ validated                                                          │
│ INV-06-00026   │ 2025-08-18   │ 2025-09-02 │ Aegis Facility Management │ 4960│
│ 02.01   │ validated                                                          │
│ INV-05-00027   │ 2025-09-12   │ 2025-10-27 │ DataPipe Analytics LLP    │ 8784│
│ 59.14   │ received                                                           │
│ INV-09-00028   │ 2025-07-06   │ 2025-08-05 │ PrimePack Industries      │ 1085│
│ 67.08   │ approved                                                           │
│ INV-14-00029   │ 2026-01-02   │ 2026-01-17 │ SafeGuard Security Servic │ 9235│
│ 09.68   │ on_hold                                                            │
│   ... and 51 more rows                                                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query retrieves a list of all invoices that are considered 'unpaid'. T│
│ his includes invoices with statuses of 'received', 'validated', 'approved', '│
│ on_hold', or 'partially_paid'. The query joins the invoices and vendors table│
│ s to display key details for each unpaid bill, such as the invoice number, re│
│ levant dates, vendor name, total amount, and its current status.             │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 0ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q12. Who are our top 5 vendors?

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : Who are our top 5 vendors?                                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT v.name, SUM(i.grand_total) AS total_invoice_value                   │
│   FROM invoices i                                                            │
│   JOIN vendors v ON i.vendor_id = v.id                                       │
│   GROUP BY v.name                                                            │
│   ORDER BY total_invoice_value DESC                                          │
│   LIMIT 5                                                                    │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (5 rows)                                                             │
│ name                      │ total_invoice_value                              │
│ ───────────────────────────────────────────────                              │
│ AlphaConsult Partners     │ 35702708.36                                      │
│ RapidBuild Construction   │ 33756478.36                                      │
│ DataPipe Analytics LLP    │ 24020168.13                                      │
│ NovaChem Supplies         │ 23052665.11                                      │
│ SafeGuard Security Servic │ 17674307.11                                      │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query identifies the top 5 vendors based on the total value of all inv│
│ oices associated with them. It calculates the sum of the `grand_total` for ea│
│ ch vendor from the `invoices` table and then returns the top 5 vendors with t│
│ he highest total invoice value.                                              │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: HIT | cache | 0ms]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Q13. Compare Q3 2025 invoice volume with Q4 2025.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Question  : Compare Q3 2025 invoice volume with Q4 2025.                     │
├──────────────────────────────────────────────────────────────────────────────┤
│ SQL                                                                          │
│   SELECT SUM(CASE WHEN STRFTIME('%m', i.invoice_date) IN ('07', '08', '09') T│
│ HEN 1 ELSE 0 END) AS q3_2025_invoice_volume, SUM(CASE WHEN STRFTIME('%m', i.i│
│ nvoice_date) IN ('10', '11', '12') THEN 1 ELSE 0 END) AS q4_2025_invoice_volu│
│ me                                                                           │
│   FROM invoices AS i                                                         │
│   WHERE STRFTIME('%Y', i.invoice_date) = '2025' AND STRFTIME('%m', i.invoice_│
│ date) >= '07'                                                                │
├──────────────────────────────────────────────────────────────────────────────┤
│ ⚠ Assumption: The term 'invoice volume' is interpreted as the total number (c│
│ ount) of invoices.                                                           │
│   Alternatives: The query could be modified to compare the total value (sum o│
│ f 'grand_total') of invoices for the same periods. · The query could be modif│
│ ied to compare the total taxable amount (sum of 'total_taxable_amount') of in│
│ voices for the same periods.                                                 │
├──────────────────────────────────────────────────────────────────────────────┤
│ Results (1 row)                                                              │
│ q3_2025_invoice_volume │ q4_2025_invoice_volume                              │
│ ───────────────────────────────────────────────                              │
│ 29                     │ 34                                                  │
├──────────────────────────────────────────────────────────────────────────────┤
│ Explanation                                                                  │
│   This query compares the invoice volume (count of invoices) between Q3 and Q│
│ 4 of the year 2025. It uses a conditional SUM to count invoices based on the │
│ month of the invoice date, separating them into Q3 (July, August, September) │
│ and Q4 (October, November, December) totals within a single row for easy comp│
│ arison.                                                                      │
├──────────────────────────────────────────────────────────────────────────────┤
│ [cache: MISS | gemini-2.5-pro | 0ms]                                         │
└──────────────────────────────────────────────────────────────────────────────┘
```