"""Cross-check packaged Tableau data against embedded Power Query rows with the standard library."""
from pathlib import Path
from xml.etree import ElementTree as ET
from collections import Counter
from math import isclose
import base64
import csv
import gzip
import io
import json
import re
import zipfile

HERE=Path(__file__).resolve().parent
OUT=HERE.parent/'output'
model=json.loads((OUT/'PowerBI/Claims.SemanticModel/model.bim').read_text(encoding='utf-8'))['model']
def read(data):
    return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
facts={}
for t in model['tables']:
    expression=t['partitions'][0]['source']['expression'][1]
    raw=''.join(re.findall('"([a-zA-Z0-9+/=]+)"',expression))
    content=gzip.decompress(base64.b64decode(raw))
    assert content==(OUT/'data'/(t['name']+'.csv')).read_bytes()
    facts[t['name']]=read(content)
with zipfile.ZipFile(HERE/'Healthcare-Claims-Tableau.twbx') as z:
    assert z.testzip() is None
    root=ET.fromstring(z.read('Claims.twb'))
    assert root.get('source-build','').strip(), 'Missing Tableau source-build'
    assert not root.findall('windows/window/zoom'), 'Zoom requires a viewpoint'
    assert (HERE/'Claims.twb').read_bytes()==z.read('Claims.twb'), 'TWB and TWBX differ'
    for kind,count,expected in [('worksheet',16,['cards','viewpoint']),
                                 ('dashboard',4,['viewpoints','active','device-preview'])]:
        windows=root.findall(f'windows/window[@class="{kind}"]')
        views=root.findall(f'{kind}s/{kind}')
        assert len(windows)==len(views)==count
        assert {x.get('name') for x in windows}=={x.get('name') for x in views}
        for w in windows:
            assert [c.tag for c in w]==expected
            assert len(w.findall('.//viewpoint/zoom'))==(1 if kind=='worksheet' else 4)
    print('PASS: source-build, 16 worksheet windows, 4 dashboard windows and packaged XML.')
    assert len(root.findall('dashboards/dashboard'))==4
    ws={x.get('name') for x in root.findall('worksheets/worksheet')}
    assert len(ws)==16 and {z.get('name') for z in root.findall('.//zone[@name]')}==ws
    for sheet in root.findall('worksheets/worksheet'):
        instances={x.get('name') for x in sheet.findall('.//column-instance')}
        for shelf in ('rows','cols'):
            for key in re.findall(r'\.(\[[^]]+\])',sheet.findtext('table/'+shelf)):
                assert key in instances
    sources={}
    for ds in root.findall('datasources/datasource'):
        c=ds.find('.//connection[@class="textscan"]')
        path=c.get('directory')+'/'+c.get('filename')
        assert z.read(path)==(HERE/path).read_bytes()
        sources[ds.get('caption')]=read(z.read(path))
        assert list(sources[ds.get('caption')][0])==[x.get('name') for x in ds.findall('.//relation/columns/column')]
members={x['MemberKey']:x for x in facts['Member']}
checks=[]
def add(data,key):
    return sum(float(r[key]) for r in data)
def match(a,b):
    if not isclose(a,b,abs_tol=0.000001):
        raise ValueError(f'{a} and {b} disagree')
for year in ['2024','2025']:
    for plan in ['All','Core','Plus']:
        for region in ['All','Central','Coastal','North']:
            def selected(r):
                return plan in ('All',r['Plan']) and region in ('All',r['Region'])
            def filtered(name):
                return [r for r in sources[name] if selected(r) and r['PlanYear']==year]
            def detail(name):
                return [r for r in facts[name] if r['MonthKey'][:4]==year and selected(members[r['MemberKey']])]
            e=detail('Coverage')
            c=detail('Claim')
            p=filtered('Population')
            r=filtered('Review')
            m=filtered('Members')
            spend=Counter()
            for claim in c:
                spend[claim['MemberKey']]+=int(claim['PaidCents'])
            total=sum(spend.values())/100
            den=sum(x['Status']=='Denied' for x in c)
            ed=sum(x['Status']=='Paid' and x['Service']=='Emergency' for x in c)
            high=sum(v>=2500000 for v in spend.values())
            for g in (p,r,m):
                match(total,add(g,'Payments'))
            for g in (p,m):
                match(len(e),add(g,'Exposure'))
            for g in (p,r):
                match(len(c),add(g,'FinalClaims'))
                match(den,add(g,'Denied'))
            match(ed,add(p,'EDVisits'))
            match(high,add(m,'HighMembers'))
            match(len(set(x['MemberKey'] for x in e)),add(m,'Enrolled'))
            match(sum(v for v in spend.values() if v>=2500000)/100,add(m,'HighPaid'))
            match(sum(x['Reason']=='Authorization' for x in c),add(r,'AuthDenied'))
            checks.append([year,plan,region,len(e),len(c),den,round(total,2),round(total/len(e),2),
                           round(100*den/len(c),2),round(ed*12000/len(e),1),high,'PASS'])
            if plan==region=='All':
                sql=next(x for x in read((OUT/'data/Annual.csv').read_bytes()) if x['PlanYear']==year)
                match(float(sql['PaidPMPM']),round(total/len(e),2))
                match(float(sql['DenialPct']),round(100*den/len(c),2))
            for svc in {x['Service'] for x in c}:
                a=[x for x in c if x['Service']==svc]
                b=[x for x in r if x['Service']==svc]
                match(len(a),add(b,'FinalClaims'))
                match(sum(x['Status']=='Denied' for x in a),add(b,'Denied'))
                match(sum(int(x['PaidCents']) for x in a)/100,add(b,'Payments'))
for row in sources['Bridge']:
    def unit(year):
        c=[x for x in facts['Claim'] if x['Service']==row['Service'] and x['MonthKey'][:4]==year and x['Status']=='Paid']
        return len(c)/sum(x['MonthKey'][:4]==year for x in facts['Coverage']),add(c,'PaidCents')/100/len(c)
    u0,p0=unit('2024')
    u1,p1=unit('2025')
    match(float(row['UseEffect']),(u1-u0)*p0)
    match(float(row['PriceMixEffect']),(p1-p0)*u1)
    match(float(row['NetChange']),u1*p1-u0*p0)
with (HERE/'Reconciliation.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f)
    writer.writerow(['Year','Plan','Region','MemberMonths','FinalClaims','Denied','PaymentsUSD',
                     'PaidPMPM','DeniedPercent','EmergencyPer1000','HighMembers','DataCheck'])
    writer.writerows(checks)
print('PASS: 24 cohorts, 120 service cells and 5 service bridges, using embedded source data.')

annual=list(csv.DictReader((OUT/'data/Annual.csv').open(encoding='utf-8-sig')))
e0,e1=[int(r['MemberMonths']) for r in annual]
t0,t1=[int(r['PaidCents'])/100 for r in annual]
volume=(e1-e0)*t0/e0
cost=(t1/e1-t0/e0)*e1
match(volume+cost,t1-t0)
with (HERE/'PaymentBridge.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f)
    writer.writerow(['Step','Dollars','ShareOfGrowthPct'])
    for name,amount in [('Coverage volume',volume),('Paid PMPM',cost),('Total growth',t1-t0)]:
        writer.writerow([name,round(amount,2),round(100*amount/(t1-t0),2)])
