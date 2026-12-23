# Tableau companion | Medical claims review

**Decision question.** How much of the change in medical spending came from covering more member months, and where did costs rise after adjusting for enrollment?

Open **Healthcare-Claims-Tableau.twbx** in Tableau Desktop. This packaged workbook contains four CSV sources and 16 editable worksheets in four dashboards. The unpacked alternative is Claims.twb beside Data/. The workbook was generated as XML and checked for window structure and embedded data consistency. Visual rendering and formula evaluation still need confirmation in Tableau Desktop.

## A 90-second walkthrough

1. **Plan performance.** Paid PMPM rose from $260.50 to $272.71. In the North region, paid emergency encounters rose from 305 to 575 per 1,000 member-years. Check access, coding and population changes before assigning a cause.
2. **Cost bridge.** Emergency use added $9.21 PMPM out of the $10.26 emergency change. For inpatient care, fewer paid admissions offset much of the rise in average payment. The bridge compares complete years across the entire plan.
3. **Denial review.** In 2025, 237 of 310 imaging denials were authorization-related. Examine resubmissions and documentation before reporting lower payments as savings.
4. **Member spending.** The count with at least $25,000 paid in a year rose from 11 to 29. Small counts and partial coverage make these results sensitive to a few events.

## Payment bridge

| Step | Change in dollars | Share of growth |
| --- | ---: | ---: |
| More covered months at the 2024 PMPM | $1,073,004.75 | 74.26% |
| Higher PMPM at 2025 exposure | $371,918.18 | 25.74% |
| Total change | $1,444,922.93 | 100.00% |

This sequential decomposition assigns the interaction to the PMPM step. Calculate from unrounded dollars per member month. A different ordering changes attribution. The enrollment term describes a volume effect, not a causal estimate of membership trends.

## Grain and filters

| Source | One row per | Appropriate analysis |
| --- | --- | --- |
| Population | Month, plan, region, age | Paid PMPM, emergency events and enrollment. Covered months with no claims are retained. |
| Bridge | Service | Annual all-plan PMPM differences. No population filters apply. |
| Review | Year, service, provider, plan, region | Denials, authorization, processing time and unit payments. |
| Members | Year, plan, region, age | Member-year counts, annual threshold and concentration. |

Use these as separate sources. A physical join between aggregates multiplies amounts. For custom filters, open a worksheet and drag Plan or Region to Filters, then choose Show Filter. Apply only to worksheets using that data source. Use one year at a time for member counts. The CSV columns for payments are dollars. Raw Power BI fact amounts are cents.

## Reproduction

From the complete package root, run the following commands with Python 3.12.

```bash
python claims.py
python excel_check.py
python Tableau/build_tableau.py
python Tableau/verify.py
```

The Tableau build reads the same generator and SQL as the original project. It writes only within Tableau/. The first two commands regenerate the original outputs, so save any Desktop edits elsewhere first. Reconciliation.csv contains 24 cohort checks based on the embedded Power Query rows. This checks input data and formulas recomputed in Python, not the output of the desktop engines.

Do not connect production data. This independent portfolio simulation uses no customer information.
