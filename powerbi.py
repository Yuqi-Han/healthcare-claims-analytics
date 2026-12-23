"""Build a portable Power BI project. Embedded Power Query data uses no external paths."""
import base64
import csv
import gzip
import json
import textwrap
import uuid

FABRIC = "https://developer.microsoft.com/json-schemas/fabric/"
ITEM = FABRIC + "item/"
REPORT = ITEM + "report/definition/"
TABLES = ["Member", "Calendar", "Provider", "Coverage", "Claim"]
MONEY = "$#,0.00;($#,0.00);$0.00"
RATE = "0.00%"
COUNT = "#,0"
MEASURES = {
    "Plan paid": ("DIVIDE(SUM('Claim'[PaidCents]),100)", MONEY),
    "Allowed amount": ("DIVIDE(SUM('Claim'[AllowedCents]),100)", MONEY),
    "Member months": ("COUNTROWS('Coverage')", COUNT),
    "Enrolled members": ("DISTINCTCOUNT('Coverage'[MemberKey])", COUNT),
    "Paid PMPM": ("DIVIDE([Plan paid],[Member months])", MONEY),
    "Final claims": ("COUNTROWS('Claim')", COUNT),
    "Denied claims": ("""CALCULATE([Final claims], 'Claim'[Status] = "Denied") + 0""", COUNT),
    "Paid events": ("""CALCULATE([Final claims], 'Claim'[Status] = "Paid") + 0""", COUNT),
    "Denial rate": ("DIVIDE([Denied claims],[Final claims])", RATE),
    "Paid per event": ("DIVIDE([Plan paid],[Paid events])", MONEY),
    "Events per 1000": ("DIVIDE([Paid events]*12000,[Member months])", "#,0.0"),
    "Mean processing days": ("AVERAGE('Claim'[Lag])", "0.0"),
    "High spend members": ("IF(HASONEVALUE('Calendar'[PlanYear]),COUNTROWS(FILTER(VALUES('Member'[MemberKey]),[Plan paid]>=25000))+0)", COUNT),
}


def save(file, obj):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def model_table(folder, table):
    file = folder / "data" / (table + ".csv")
    with file.open(encoding="utf-8-sig") as stream:
        fields = next(csv.reader(stream))
    columns, types = [], []
    for name in fields:
        numeric = name.endswith(("Key","Cents")) or name in ["PlanYear","Days","Lag"]
        columns.append(dict(name=name, sourceColumn=name, dataType="int64" if numeric else "string",
                            summarizeBy="none"))
        types.append('{"%s", %s}' % (name, "Int64.Type" if numeric else "type text"))
    data = base64.b64encode(gzip.compress(file.read_bytes(),mtime=0)).decode()
    chunks = json.dumps(textwrap.wrap(data, 24000))
    query = [
        "let",
        '    Payload = Text.Combine({' + chunks[1:-1] + '}, ""),',
        "    Raw = Binary.Decompress(Binary.FromText(Payload,BinaryEncoding.Base64),Compression.GZip),",
        '    Rows = Csv.Document(Raw,[Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
        "    Headers = Table.PromoteHeaders(Rows,[PromoteAllScalars=true]),",
        '    Typed = Table.TransformColumnTypes(Headers,{' + ", ".join(types) + '}, "en-US")',
        "in", "    Typed"]
    result = dict(name=table, columns=columns,
                  partitions=[dict(name=table,mode="import",source=dict(type="m",expression=query))])
    if table=="Claim":
        result["measures"]=[dict(name=k,expression=v,formatString=f) for k,(v,f) in MEASURES.items()]
    return result


def visual(kind, index, bounds, roles):
    query = {}
    for role, fields in roles.items():
        projections=[]
        for field in fields:
            if "." in field:
                table, prop=field.split(".")
                key="Column"
            else:
                table,prop,key="Claim",field,"Measure"
                assert field in MEASURES
            ref={"Expression":{"SourceRef":{"Entity":table}},"Property":prop}
            projections.append(dict(field={key:ref},queryRef=table+"."+prop,nativeQueryRef=prop))
        query[role]={"projections":projections}
    x,y,w,h=bounds
    return {"$schema":REPORT+"visualContainer/2.1.0/schema.json",
            "name":f"{index:020x}","position":dict(x=x,y=y,width=w,height=h,z=index,tabOrder=index),
            "visual":dict(visualType=kind, query=dict(queryState=query))}


def package(folder):
    root = folder / "PowerBI"
    model = root / "Claims.SemanticModel"
    report = root / "Claims.Report"
    save(root/"Claims.pbip",{"$schema":FABRIC+"pbip/pbipProperties/1.0.0/schema.json",
        "version":"1.0","artifacts":[{"report":{"path":report.name}}],"settings":{"enableAutoRecovery":True}})
    save(report/"definition.pbir",{"$schema":ITEM+"report/definitionProperties/2.0.0/schema.json",
        "version":"4.0","datasetReference":{"byPath":{"path":"../"+model.name}}})
    save(model/"definition.pbism",{"$schema":ITEM+"semanticModel/definitionProperties/1.0.0/schema.json",
        "version":"1.0","settings":{}})
    links=[]
    for fact in ["Coverage","Claim"]:
        for dim in ["Calendar","Member"] + (["Provider"] if fact=="Claim" else []):
            key="MonthKey" if dim=="Calendar" else dim+"Key"
            links.append(dict(name=str(uuid.uuid5(uuid.NAMESPACE_URL,fact+dim)),fromTable=fact,fromColumn=key,
                              toTable=dim,toColumn=key, crossFilteringBehavior="oneDirection"))
    tables=[model_table(folder,t) for t in TABLES]
    save(model/"model.bim",dict(compatibilityLevel=1601,
         model=dict(culture="en-US",defaultPowerBIDataSourceVersion="powerBI_V3",
                    tables=tables,relationships=links)))
    (root/"Measures.dax").write_text("\n\n".join(k+" = "+v for k,(v,_) in MEASURES.items()),encoding="utf-8")
    definition=report/"definition"
    save(definition/"version.json",{"$schema":REPORT+"versionMetadata/1.0.0/schema.json","version":"2.0.0"})
    save(definition/"report.json",{"$schema":REPORT+"report/2.1.0/schema.json","themeCollection":{}})
    pages=[
        ("Annual review","Calendar.PlanYear","Paid PMPM","Calendar.MonthLabel",
         ["Final claims","Member months","Plan paid","Paid PMPM","Denial rate"]),
        ("Service use","Claim.Service","Events per 1000","Claim.Service",
         ["Paid events","Paid per event","Events per 1000","Plan paid","Paid PMPM"]),
        ("Denials","Claim.Service","Denial rate","Provider.Facility",
         ["Final claims","Denied claims","Denial rate","Mean processing days"]),
        ("Members","Member.AgeBand","Paid PMPM","Member.Region",
         ["Enrolled members","Member months","Paid PMPM","High spend members"])]
    ids=[]
    for i,(title,dimension,value,axis,metrics) in enumerate(pages,1):
        pid=f"{i:020x}"
        ids.append(pid)
        sub=definition/"pages"/pid
        save(sub/"page.json",{"$schema":REPORT+"page/2.0.0/schema.json","name":pid,
             "displayName":title,"displayOption":"FitToPage","height":720,"width":1280})
        plots=[("slicer",(20+420*j,10,400,95),{"Values":[field]})
               for j,field in enumerate(["Calendar.PlanYear","Member.Plan","Member.Region"])]
        plots.extend([
            ("lineChart" if i==1 else "clusteredBarChart",(20,120,1240,300),{"Category":[axis],"Y":[value]}),
            ("tableEx",(20,438,1240,260),{"Values":[dimension]+metrics})])
        for j,plot in enumerate(plots):
            obj=visual(plot[0],100*i+j,*plot[1:])
            save(sub/"visuals"/obj["name"]/"visual.json",obj)
    save(definition/"pages/pages.json",{"$schema":REPORT+"pagesMetadata/1.0.0/schema.json",
         "pageOrder":ids,"activePageName":ids[0]})
