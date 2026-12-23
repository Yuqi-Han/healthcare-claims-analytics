-- One synthetic row per final claim. Keep the earliest identical ID and flag subsequent copies.
CREATE TABLE Audit AS
WITH ranked AS (
 SELECT *, row_number() OVER (PARTITION BY ClaimKey ORDER BY rowid) AS occurrence
 FROM RawClaim
)
SELECT r.*, CASE
 WHEN occurrence>1 THEN 'Duplicate copy'
 WHEN e.MemberKey IS NULL THEN 'No active coverage'
 WHEN p.ProviderKey IS NULL THEN 'Unknown provider'
 WHEN min(BilledCents,AllowedCents,PaidCents,ShareCents)<0 THEN 'Negative amount'
 WHEN AllowedCents> BilledCents OR PaidCents+ShareCents<>AllowedCents THEN 'Payment imbalance'
 WHEN Status NOT IN ('Denied','Paid') OR (Status='Denied' AND AllowedCents<>0)
   OR (Status='Paid' AND PaidCents=0) THEN 'Status conflict'
 ELSE 'Accepted' END Issue
FROM ranked r LEFT JOIN Coverage e USING(MemberKey,MonthKey)
LEFT JOIN Provider p USING(ProviderKey);

CREATE VIEW Exceptions AS SELECT ClaimKey,Issue,PaidCents FROM Audit WHERE Issue<>'Accepted';
CREATE TABLE Claim AS SELECT ClaimKey,MemberKey,MonthKey,ProviderKey,Service,Status,Reason,
 BilledCents,AllowedCents,PaidCents,ShareCents,Days,Lag FROM Audit WHERE Issue='Accepted';
CREATE UNIQUE INDEX claim_id ON Claim(ClaimKey);
CREATE INDEX person_month ON Claim(MemberKey,MonthKey);
CREATE VIEW Detail AS SELECT * FROM Claim JOIN Member USING(MemberKey)
 JOIN Calendar USING(MonthKey) JOIN Provider USING(ProviderKey);

-- Aggregate before joining to avoid multiplying member months. Zero-claim months remain in scope.
CREATE VIEW MemberYear AS
WITH cost AS (SELECT MemberKey,MonthKey,sum(PaidCents) paid FROM Claim GROUP BY 1,2)
SELECT MemberKey,PlanYear,Plan,Region,AgeBand,count(*) Months,coalesce(sum(paid),0) Cost
FROM Coverage JOIN Calendar USING(MonthKey) JOIN Member USING(MemberKey)
LEFT JOIN cost USING(MemberKey,MonthKey) GROUP BY MemberKey,PlanYear;

CREATE VIEW Monthly AS
WITH enrollment AS (SELECT MonthKey,count(*) MemberMonths FROM Coverage GROUP BY 1)
SELECT MonthKey, MemberMonths,count(ClaimKey) Claims,sum(Status='Denied') Denied,
 sum(PaidCents) PaidCents,sum(AllowedCents) AllowedCents,
 round(sum(PaidCents)/100.0/MemberMonths,2) PaidPMPM
FROM enrollment LEFT JOIN Claim USING(MonthKey) GROUP BY MonthKey;
CREATE VIEW Annual AS
SELECT PlanYear,sum(MemberMonths) MemberMonths,sum(Claims) Claims,sum(Denied) Denied,
 sum(PaidCents) PaidCents,sum(AllowedCents) AllowedCents,
 round(sum(PaidCents)/100.0/sum(MemberMonths),2) PaidPMPM,
 round(100.0*sum(Denied)/sum(Claims),2) DenialPct
FROM Monthly JOIN Calendar USING(MonthKey) GROUP BY PlanYear ORDER BY PlanYear;

-- Sequential bridge: change utilization at prior unit cost, then unit cost at current utilization.
CREATE VIEW Drivers AS
WITH rates AS (
 SELECT PlanYear,Service,count(*)*1.0/MemberMonths u,avg(d.PaidCents)/100.0 price
 FROM Detail d JOIN Annual USING(PlanYear) WHERE Status='Paid' GROUP BY 1,2
)
SELECT a.Service,a.u*a.price BasePMPM,b.u*b.price CurrentPMPM,
 (b.u-a.u)*a.price UseEffect,(b.price-a.price)*b.u PriceMixEffect,
 b.u*b.price-a.u*a.price NetChange
FROM rates a JOIN rates b USING(Service)
WHERE a.PlanYear=2024 AND b.PlanYear=2025 ORDER BY NetChange DESC;
