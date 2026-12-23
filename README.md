# Healthcare Claims Analytics | Power BI & Tableau

[**Explore the live dashboard**](https://yuqi-han.github.io/healthcare-claims-analytics/) · [Download the Power BI project and CSVs](https://yuqi-han.github.io/healthcare-claims-analytics/Claims-BI.zip) · [Download Tableau (.twbx)](https://github.com/Yuqi-Han/healthcare-claims-analytics/raw/refs/heads/main/Tableau/Healthcare-Claims-Tableau.twbx) · [Check the latest build](https://github.com/Yuqi-Han/healthcare-claims-analytics/actions)

Why did plan payments rise in 2025? This independent study follows two years of fictional health plan enrollment and medical claims. It separates membership growth from cost per member, then breaks the change down by service use and average payment.

[![Health plan review with monthly PMPM trends and service contributions](https://yuqi-han.github.io/healthcare-claims-analytics/overview.png)](https://yuqi-han.github.io/healthcare-claims-analytics/)

## Findings and follow-up

| Measure | 2024 | 2025 |
| --- | ---: | ---: |
| Covered member months | 26,336 | 30,455 |
| Final medical claims | 13,739 | 15,694 |
| Plan payments | $6,860,561.57 | $8,305,484.50 |
| Paid per member per month (PMPM) | $260.50 | $272.71 |
| Denial rate | 6.77% | 7.95% |

**Enrollment explains 74.26% of the payment increase.** At 2024 PMPM, additional member months explain $1,073,004.75 of the $1,444,922.93 increase. Higher PMPM at 2025 enrollment accounts for the remaining $371,918.18. [Payment bridge](Tableau/PaymentBridge.csv)

**Emergency use explains most of the $12.21 PMPM increase.** Emergency care contributed $10.26 PMPM, including $9.21 from higher utilization. Select North under Utilization. Paid emergency encounters rose from 305 to 575 per 1,000 member-years there. Review access to primary care and changes in case mix before proposing an intervention.

**Inpatient costs moved in opposite directions.** Fewer admissions lowered PMPM by $13.92 while higher average payments added $19.16. Check severity and provider mix before attributing the difference to contract rates.

**Imaging payments fell while denials rose.** Imaging denials increased from 95 of 1,497 claims to 310 of 1,611. In 2025, 237 were authorization-related. Audit documentation and resubmissions before treating the payment decline as savings.

These patterns were deliberately introduced in the generator. They illustrate an investigation and do not estimate real patient outcomes, employer performance or industry benchmarks.

## Reproduce the study

Download the source ZIP from **Code → Download ZIP** and extract it. On Windows, double-click **START.bat**. Alternatively, run the following commands from the project root with Python 3.12. The local build uses only the standard library.

```bash
python -m unittest -v
python claims.py
python excel_check.py
```

- **Browser** — Open `output/index.html` offline. Use plan and region filters across six views. Data quality covers the entire two-year input by design.
- **Tableau Desktop** — [Workbook guide](Tableau/README.md) · [Data checks](Tableau/Reconciliation.csv). Four dashboards cover plan performance, costs, denials and member spending. Run `python Tableau/verify.py` after `python claims.py` to compare packaged data against Power BI inputs. Desktop rendering and calculations still need verification.
- **Power BI Desktop** — Extract the BI download, keep the folders together, open `PowerBI/Claims.pbip` and select Refresh. The open project uses PBIR report definitions and an import model with embedded Power Query tables. Four pages include annual review, service use, denials and members. Select one year for high-spend counts. The report can be saved locally as a PBIX after verification.
- **Excel** — Open `data/ExcelCheck.csv` in Excel with a comma delimiter and English formula syntax. The last two rows compare independently grouped monthly facts with SQL. H26, H27, K26 and K27 should all be zero. Save as an Excel workbook to retain formulas after editing. This CSV is generated from trusted numeric demo inputs.
- **Automated checks** — The workflow runs on Windows and Linux. Its Chromium job checks all 12 filter combinations and seven mobile-width views. To reproduce that optional check, install Playwright and its Chromium browser, then run `python test_claims.py`.

## Model and controls

The [generator](claims.py) builds 3,200 fictional members across two plans, three regions and twelve provider networks. [SQL](analysis.sql) checks the claims before analytical joins. The [Power BI builder](powerbi.py) embeds the same five model tables. The [Excel check](excel_check.py) independently reads the exported facts.

| Table | Grain and role |
| --- | --- |
| Member | One row per synthetic ID with fixed plan, region and age band |
| Calendar | One row per service month |
| Provider | One row per provider network |
| Coverage | One row per covered member and month, including zero-use months |
| Claim | One final claim per simulated encounter, with payments in integer cents |

Member and Calendar each filter both facts. Provider filters Claim only. Provider and service slices use the entire selected plan population for exposure. The two fact tables have no direct relationship.

Of 29,438 submitted rows, five are held out. The register includes an exact duplicate, an uncovered member, an invalid provider, a negative payment and a payment imbalance. The first copy is retained only because this fixture deliberately repeats an identical record. Production adjustments and reversals would need version-aware adjudication logic.

## Metric definitions

- Paid PMPM equals plan payments divided by covered member months. Annual results use annual totals. Allowed amount includes member responsibility.
- The service bridge applies the change in paid events per member month at the prior average payment, then the change in average payment at current use. Display rounding can introduce a cent of difference.
- Denial rate equals denied final claims divided by all accepted final claims. Denied claims have zero allowed and paid amounts. Each denied claim receives a single reason.
- Paid events per 1,000 member-years equal paid encounters times 12,000 divided by covered member months. Length of stay covers paid admissions only.
- High-spend members reach $25,000 in annual payments. Partial enrollment is included without annualizing the threshold. Provider comparisons are descriptive and unadjusted.

All source rows are synthetic. The study excludes pharmacy, runout, reversals, real identities and client materials. The Power BI source files are generated and structurally tested. Desktop rendering and DAX results still require a local Power BI refresh.
