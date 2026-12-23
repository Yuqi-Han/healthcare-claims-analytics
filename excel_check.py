"""Write an Excel-ready monthly tie-out using independently grouped fact rows."""
import csv
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parent / "output" / "data"


def read(table):
    with (DATA / (table + ".csv")).open(encoding="utf-8-sig",newline="") as stream:
        yield from csv.DictReader(stream)


def build():
    months = Counter(r["MonthKey"] for r in read("Coverage"))
    paid, count, denials = Counter(), Counter(), Counter()
    for r in read("Claim"):
        key = r["MonthKey"]
        paid[key] += int(r["PaidCents"])
        count[key] += 1
        denials[key] += int(r["Status"] == "Denied")
    with (DATA/"ExcelCheck.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        out = csv.writer(stream)
        out.writerow(["Period","Member months","Claims","Denied","Plan paid cents",
                      "PMPM USD","SQL PMPM","PMPM gap","Denial pct","SQL denial pct","Rate gap pp"])
        for i, key in enumerate(sorted(months),2):
            out.writerow([int(key),months[key],count[key],denials[key],paid[key],
                          f"=E{i}/100/B{i}","","",f"=D{i}/C{i}*100"])
        for i, row in enumerate(read("Annual"),26):
            first=2+12*(i-26)
            sums=[f"=SUM({col}{first}:{col}{first+11})" for col in "BCDE"]
            out.writerow([int(row["PlanYear"]),*sums,f"=ROUND(E{i}/100/B{i},2)",
                          float(row["PaidPMPM"]),f"=ROUND(F{i}-G{i},2)",f"=ROUND(D{i}/C{i}*100,2)",
                          float(row["DenialPct"]),f"=ROUND(I{i}-J{i},2)"])
            assert sum(v for k,v in paid.items() if k.startswith(row["PlanYear"]))==int(row["PaidCents"])
    print("Excel check ready. Compare H26:H27 and K26:K27 with zero.")


if __name__=="__main__":
    build()
