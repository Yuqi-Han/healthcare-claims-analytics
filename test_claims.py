"""Independent controls for source integrity, PMPM, the bridge and portable model."""
import base64
import gzip
import json
import re
import tempfile
import unittest
from pathlib import Path

import claims


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=claims.sqlite3.connect(":memory:")
        cls.db.row_factory=claims.sqlite3.Row
        claims.generate(cls.db)
        cls.data=claims.extract(cls.db)
        cls.tmp=tempfile.TemporaryDirectory()
        cls.folder=Path(cls.tmp.name)
        old=claims.OUT
        try:
            claims.OUT=cls.folder
            claims.build()
        finally:
            claims.OUT=old

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        cls.db.close()

    def value(self,query):
        return self.db.execute(query).fetchone()[0]

    def test_duplicate_control(self):
        self.assertEqual(self.value("SELECT count(*)-count(DISTINCT ClaimKey) FROM Claim"),0)
        self.assertEqual(self.value("SELECT count(*) FROM Claim WHERE ClaimKey=1"),1)

    def test_exception_register(self):
        self.assertEqual({r["Issue"] for r in self.data["exceptions"]},
                         {"Duplicate copy","Unknown provider","No active coverage","Negative amount","Payment imbalance"})

    def test_conservation(self):
        q=self.data["control"][0]
        self.assertEqual(q["raw"],q["valid"]+len(self.data["exceptions"]))
        self.assertEqual(q["submitted"]-q["held"],self.value("SELECT sum(PaidCents) FROM Claim"))

    def test_balances(self):
        self.assertEqual(self.value("SELECT count(*) FROM Claim WHERE ShareCents+PaidCents<>AllowedCents OR AllowedCents>BilledCents OR PaidCents<0"),0)

    def test_denied(self):
        self.assertEqual(self.value("SELECT sum(AllowedCents) FROM Claim WHERE Status='Denied'"),0)

    def test_joins(self):
        self.assertEqual(self.value("SELECT count(*) FROM Detail JOIN Coverage USING(MemberKey,MonthKey)"),29433)

    def test_exposure_includes_nonusers(self):
        self.assertGreater(self.value("SELECT count(*) FROM MemberYear WHERE Cost=0"),0)
        self.assertEqual(self.value("SELECT sum(Months) FROM MemberYear"),56791)

    def test_annual(self):
        for year,mm,paid,pmpm in [(2024,26336,686056157,260.50),(2025,30455,830548450,272.71)]:
            row=self.db.execute("SELECT * FROM Annual WHERE PlanYear=?",(year,)).fetchone()
            self.assertEqual((row["MemberMonths"],row["PaidCents"],row["PaidPMPM"]),(mm,paid,pmpm))
            self.assertEqual(round(paid/100/mm,2),pmpm)

    def test_bridge(self):
        rows=claims.rows(self.db,"SELECT * FROM Drivers")
        self.assertEqual(len(rows),5)
        self.assertEqual(rows[0]["Service"],"Emergency")
        for r in rows:
            self.assertAlmostEqual(r["UseEffect"]+r["PriceMixEffect"],r["NetChange"])
        self.assertAlmostEqual(sum(r["NetChange"] for r in rows),8305484.50/30455-6860561.57/26336)

    def test_monthly(self):
        self.assertEqual(self.value("SELECT count(*) FROM Monthly"),24)
        self.assertEqual(self.value("SELECT sum(PaidCents) FROM Monthly"),1516604607)

    def test_filters(self):
        for y in (2024,2025):
            for plan in claims.PLANS:
                for region in claims.REGIONS:
                    def group(k):
                        return [x for x in self.data[k] if x["p"]==plan and x["r"]==region and x.get("y",x.get("m",0)//100)==y]
                    self.assertEqual(len(group("exposure")),12)
                    def total(k,field):
                        return sum(x[field] for x in group(k))
                    self.assertEqual(total("members","mm"),total("exposure","n"))
                    self.assertEqual(total("members","v"),total("spend","v"))
                    self.assertEqual(total("providers","v"),total("spend","v"))
                    self.assertEqual(total("denials","n"),total("spend","n")-total("spend","a"))

    def test_public_report(self):
        html=(self.folder/"index.html").read_text(encoding="utf-8")
        for token in ("__PAYLOAD__","MemberKey","<script src="):
            self.assertNotIn(token,html)

    def test_model(self):
        model=json.loads((self.folder/"PowerBI/Claims.SemanticModel/model.bim").read_text(encoding="utf-8"))["model"]
        self.assertEqual(len(model["relationships"]),5)
        self.assertEqual(len(model["tables"]),5)
        for t in model["tables"]:
            line=t["partitions"][0]["source"]["expression"][1]
            raw="".join(re.findall(r'"([a-zA-Z0-9+/=]+)"',line))
            self.assertEqual(gzip.decompress(base64.b64decode(raw)),(self.folder/"data"/(t["name"]+".csv")).read_bytes())

    def test_report_pages(self):
        self.assertEqual(len(list(self.folder.rglob("visual.json"))),20)
        self.assertEqual(len(list(self.folder.rglob("page.json"))),4)


def browser_checks():
    import os
    from playwright.sync_api import sync_playwright
    with sync_playwright() as api:
        browser=api.chromium.launch(executable_path=os.getenv("DEMO_BROWSER"))
        tab=browser.new_page(viewport={"width":1440,"height":985})
        errors=[]
        tab.on("pageerror",lambda error:errors.append(str(error)))
        tab.goto((claims.OUT/"index.html").as_uri())
        assert "$272.71" in tab.inner_text("body")
        tab.screenshot(path=str(claims.OUT/"overview.png"),full_page=True)
        for plan in ("All plans","Core","Plus"):
            for region in ("All regions","North","Central","Coastal"):
                tab.select_option("#plan",plan)
                tab.select_option("#region",region)
                for i in range(7):
                    tab.locator("nav button").nth(i).click()
                    body=tab.inner_text("body")
                    assert "NaN" not in body and "undefined" not in body and "Infinity" not in body
                    assert tab.locator("tbody tr").count()>0
                tab.locator("nav button").first.click()
        tab.click("#reset")
        tab.get_by_text("Cost drivers",exact=True).click()
        assert "$10.26" in tab.inner_text("body")
        tab.set_viewport_size({"width":390,"height":840})
        for i in range(7):
            tab.locator("nav button").nth(i).click()
            assert tab.evaluate("document.documentElement.scrollWidth")<=390
        assert not errors, errors
        browser.close()


if __name__=="__main__":
    browser_checks()
