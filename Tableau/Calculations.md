# Tableau calculation reference

Use each expression only with the specified source.

## Population

**PaidPMPM**

`SUM([Payments]) / SUM([Exposure])`

**DenialRate**

`SUM([Denied]) / SUM([FinalClaims])`

**EDRate**

`12000.0 * SUM([EDVisits]) / SUM([Exposure])`

## Bridge

One row per service. The SQL bridge in analysis.sql is fixed to all plans and regions. Use SUM for the dollar effects.

## Review

**DeniedShare**

`SUM([Denied]) / SUM([FinalClaims])`

**PaidPerEvent**

`IF SUM([PaidEvents]) > 0 THEN SUM([Payments]) / SUM([PaidEvents]) END`

**MeanDays**

`SUM([ProcessingDays]) / SUM([FinalClaims])`

## Members

**SpendShare**

`SUM([HighPaid]) / SUM([Payments])`

**HighShare**

`SUM([HighMembers]) / SUM([Enrolled])`

**AgePMPM**

`SUM([Payments]) / SUM([Exposure])`
