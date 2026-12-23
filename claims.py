"""Generate a synthetic two-year plan and reconcile claims before publishing."""
import csv
import json
import random
import sqlite3
import webbrowser
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
SERVICES = ["Primary care", "Specialist", "Emergency", "Inpatient", "Imaging"]
PLANS = ["Core", "Plus"]
REGIONS = ["Central", "Coastal", "North"]


def generate(db):
    rng = random.Random(231)
    db.executescript("""
    CREATE TABLE Member(MemberKey INTEGER PRIMARY KEY, Plan TEXT, Region TEXT, AgeBand TEXT);
    CREATE TABLE Calendar(MonthKey INTEGER PRIMARY KEY, PlanYear INTEGER, MonthLabel TEXT);
    CREATE TABLE Provider(ProviderKey INTEGER PRIMARY KEY, Facility TEXT);
    CREATE TABLE Coverage(MemberKey INTEGER, MonthKey INTEGER, PRIMARY KEY(MemberKey,MonthKey));
    CREATE TABLE RawClaim(ClaimKey INTEGER, MemberKey INTEGER, MonthKey INTEGER,
      ProviderKey INTEGER, Service TEXT, Status TEXT, Reason TEXT, BilledCents INTEGER,
      AllowedCents INTEGER, PaidCents INTEGER, ShareCents INTEGER, Days INTEGER, Lag INTEGER);
    """)
    months = [year*100+m for year in (2024, 2025) for m in range(1, 13)]
    db.executemany("INSERT INTO Calendar VALUES(?,?,?)", [(m,m//100,f"{m//100}-{m%100:02}") for m in months])
    db.executemany("INSERT INTO Provider VALUES(?,?)", [(i,f"Network {i:02}") for i in range(1, 13)])
    members, coverage, claims = [], [], []
    for key in range(1, 3201):
        plan = rng.choice(PLANS)
        region = rng.choice(REGIONS)
        age = rng.choices(["0–17", "18–39", "40–59", "60+"], [20,35,30,15])[0]
        members.append((key,plan,region,age))
        risk = {"0–17":0.8, "18–39":0.7, "40–59":1.15, "60+":1.8}[age]
        if rng.random() < .035:
            risk *= 3
        start = 0 if rng.random() < .61 else rng.randrange(1,21)
        end = 24 if rng.random() < .76 else rng.randrange(start+1,25)
        for month in months[start:end]:
            coverage.append((key,month))
            later = month >= 202501
            for i, service in enumerate(SERVICES):
                frequency = [.24,.145,.026,.009,.049][i]
                if later and i == 2 and region == "North":
                    frequency *= 1.75
                if rng.random() >= min(.95, risk*frequency):
                    continue
                provider = rng.randint(1,12)
                price = [115,245,1350,15800,620][i]
                trend = [1.03,1.05,1.03,1.16,1.04][i] if later else 1
                contracted = round(100*price*trend*rng.uniform(.62,1.47)*(1+provider*.009))
                billed = round(contracted*rng.uniform(1.1,1.8))
                denial = rng.random() < (.19 if later and i==4 else .067)
                reason = rng.choice(["Coding","Eligibility review","Documentation","Authorization"]) if denial else "None"
                if denial and later and i==4 and rng.random()<.72:
                    reason="Authorization"
                allowed = 0 if denial else contracted
                paid = round(allowed*(.88 if plan=="Plus" else .76))
                stay = rng.randint(1,9) if i==3 else 0
                claims.append((len(claims)+1,key,month,provider,service,"Denied" if denial else "Paid",
                               reason,billed,allowed,paid,allowed-paid,stay,rng.randint(1,35)))
    db.executemany("INSERT INTO Member VALUES(?,?,?,?)",members)
    db.executemany("INSERT INTO Coverage VALUES(?,?)",coverage)
    # Submit a repeat copy and four independently invalid events to exercise the controls.
    raw = claims + [claims[0]]
    for field, bad in [(1,99999),(3,999),(9,-1),(10,999999)]:
        row = list(claims[1])
        row[0] = len(raw)
        row[field] = bad
        raw.append(tuple(row))
    db.executemany("INSERT INTO RawClaim VALUES("+",".join(["?"]*13)+")",raw)
    db.executescript((ROOT/"analysis.sql").read_text(encoding="utf-8"))


def rows(db, sql):
    return [dict(row) for row in db.execute(sql)]


def extract(db):
    # Keep denominators independent of service and provider breakdowns.
    queries = {
        "exposure":"SELECT MonthKey m, Plan p, Region r, count(*) n FROM Coverage JOIN Member USING(MemberKey) GROUP BY 1,2,3",
        "spend":"SELECT MonthKey m,Plan p,Region r,Service s,count(*) n,sum(Status='Paid') a,sum(PaidCents) v,sum(AllowedCents) w,sum(Days*(Status='Paid')) d,sum(Lag) l FROM Detail GROUP BY 1,2,3,4",
        "denials":"SELECT PlanYear y,Plan p,Region r,Service s,Reason k,count(*) n FROM Detail WHERE Status='Denied' GROUP BY 1,2,3,4,5",
        "providers":"SELECT PlanYear y,Plan p,Region r,Facility k,count(*) n,sum(Status='Paid') a,sum(PaidCents) v FROM Detail GROUP BY 1,2,3,4",
        "members":"SELECT PlanYear y,Plan p,Region r,AgeBand k,count(*) n,sum(Months) mm,sum(Cost) v,sum(Cost>=2500000) high,sum(CASE WHEN Cost>=2500000 THEN Cost ELSE 0 END) hv FROM MemberYear GROUP BY 1,2,3,4",
        "exceptions":"SELECT ClaimKey,Issue FROM Audit WHERE Issue!='Accepted' ORDER BY ClaimKey",
        "control":"SELECT count(*) raw,count(DISTINCT ClaimKey) ids,sum(Issue='Accepted') valid,sum(PaidCents) submitted,sum(CASE WHEN Issue!='Accepted' THEN PaidCents ELSE 0 END) held FROM Audit",
    }
    return {name:rows(db,sql) for name,sql in queries.items()}


def write_table(db, name, path):
    cursor=db.execute(f"SELECT * FROM {name}")
    with path.open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.writer(stream,lineterminator="\n")
        writer.writerow([x[0] for x in cursor.description])
        writer.writerows(cursor)


def build():
    from powerbi import package
    OUT.mkdir(exist_ok=True)
    data_dir = OUT/"data"
    data_dir.mkdir(exist_ok=True)
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    generate(db)
    data=extract(db)
    for name in ["Claim","Coverage","Member","Provider","Calendar","Annual","Drivers","Exceptions","Monthly"]:
        write_table(db,name,data_dir/(name+".csv"))
    html=(ROOT/"dashboard.html").read_text(encoding="utf-8")
    (OUT/"index.html").write_text(html.replace("__PAYLOAD__",json.dumps(data,separators=(",",":"))),encoding="utf-8")
    package(OUT)
    print(rows(db,"SELECT * FROM Annual"))
    db.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--open",action="store_true")
    args=parser.parse_args()
    build()
    if args.open:
        webbrowser.open((OUT/"index.html").as_uri())
