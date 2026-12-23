"""Rebuild Tableau from the existing synthetic claims model, without touching Power BI."""
from pathlib import Path
from xml.etree import ElementTree as ET
from copy import deepcopy
import csv
import sqlite3
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import claims

DATA = HERE/'Data'
DATA.mkdir(exist_ok=True)
E = ET.SubElement
sources = {}
sheets = {}
blue = '#266B83'
teal = '#08796E'
rust = '#B55B37'
book = ET.Element('workbook', {'version':'10.5','original-version':'10.5','source-platform':'win','source-build':'10.5.0 (10500.18.0109.1050)',
                                'xmlns:user':'http://www.tableausoftware.com/xml/user'})
connections = E(book,'datasources')
worksheets = E(book,'worksheets')
dashboards = E(book,'dashboards')
windows = E(book,'windows',{'source-height':'30'})
db = sqlite3.connect(':memory:')
db.row_factory=sqlite3.Row
claims.generate(db)

# Aggregate claims before joining enrollment. Each covered month is counted once.
db.executescript("""
CREATE VIEW Population AS
WITH costs AS (
 SELECT MemberKey,MonthKey,count(*) AS Cases,sum(PaidCents) AS Cents,
 sum(Status='Denied') AS Denials,sum(Service='Emergency' AND Status='Paid') AS ER
 FROM Claim GROUP BY MemberKey,MonthKey
)
SELECT PlanYear,MonthLabel,Plan,Region,AgeBand,count(*) AS Exposure,
 coalesce(sum(Cases),0) AS FinalClaims,coalesce(sum(Cents),0)/100.0 AS Payments,
 coalesce(sum(Denials),0) AS Denied,coalesce(sum(ER),0) AS EDVisits
FROM Coverage JOIN Calendar USING(MonthKey) JOIN Member USING(MemberKey)
LEFT JOIN costs USING(MemberKey,MonthKey)
GROUP BY PlanYear,MonthLabel,Plan,Region,AgeBand;
""")

money='c"$"#,##0.00;("$"#,##0.00)'
rate='p0.00%'
dec='n#,##0.0'
integer='n#,##0'
def source(label, query, dimensions, formulas, formats):
    records = claims.rows(db,query)
    fields = list(records[0])
    filename = label+'.csv'
    with (DATA/filename).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields)
        w.writeheader()
        w.writerows(records)
    name = 'federated.'+label.lower()
    ds=E(connections,'datasource',{'name':name,'caption':label,'inline':'true','version':'10.5'})
    link=E(ds,'connection',{'class':'federated'})
    ref='textscan.'+label.lower()
    conn=E(E(link,'named-connections'),'named-connection',{'caption':filename,'name':ref})
    E(conn,'connection',{'class':'textscan','directory':'Data','filename':filename,
        'password':'','server':'','ver':'1.0','author-locale':'en_US'})
    rel=E(link,'relation',{'connection':ref,'name':filename,'table':'['+filename+']','type':'table'})
    cols=E(rel,'columns',{'character-set':'UTF-8','header':'yes','locale':'en_US',
            'separator':',','start-row':'0'})
    metadata=E(link,'metadata-records')
    E(ds,'aliases',{'enabled':'yes'})
    defs={}
    for i,k in enumerate(fields):
        dim=k in dimensions
        kind='string' if dim else ('real' if any(isinstance(r[k],float) for r in records) else 'integer')
        E(cols,'column',{'datatype':kind,'name':k,'ordinal':str(i)})
        rec=E(metadata,'metadata-record',{'class':'column'})
        for tag,value in [('remote-name',k),('remote-type',{'string':129,'real':5,'integer':20}[kind]),
                          ('local-name','['+k+']'),('parent-name','['+filename+']'),('remote-alias',k),
                          ('ordinal',i),('local-type',kind),('aggregation','Count' if dim else 'Sum'),
                          ('contains-null','false')]:
            E(rec,tag).text=str(value)
        attrs={'name':'['+k+']','datatype':kind,'role':'dimension' if dim else 'measure',
               'type':'nominal' if dim else 'quantitative'}
        if not dim:
            attrs['default-format']=formats.get(k,integer)
        defs[k]=E(ds,'column',attrs)
    for k,formula in formulas.items():
        defs[k]=E(ds,'column',{'name':'['+k+']','datatype':'real','role':'measure',
                        'type':'quantitative','default-format':formats[k]})
        E(defs[k],'calculation',{'class':'tableau','formula':formula})
    sources[label]=(name,defs,formulas,dimensions)


source('Population','SELECT * FROM Population ORDER BY MonthLabel,Plan,Region,AgeBand',
       ['PlanYear','MonthLabel','Plan','Region','AgeBand'],
       {'PaidPMPM':'SUM([Payments]) / SUM([Exposure])',
        'DenialRate':'SUM([Denied]) / SUM([FinalClaims])',
        'EDRate':'12000.0 * SUM([EDVisits]) / SUM([Exposure])'},
       {'PaidPMPM':money,'DenialRate':rate,'EDRate':dec,'Payments':money})
source('Bridge','SELECT * FROM Drivers',['Service'],{},
       dict.fromkeys(['BasePMPM','CurrentPMPM','UseEffect','PriceMixEffect','NetChange'],money))
source('Review',"""
 SELECT PlanYear,Service,Facility,Plan,Region,count(*) AS FinalClaims,
 sum(Status='Denied') AS Denied,sum(Reason='Authorization') AS AuthDenied,
 sum(Reason='Coding') AS CodingDenied,sum(Reason='Documentation') AS DocumentDenied,
 sum(Reason='Eligibility review') AS EligibilityDenied,sum(PaidCents)/100.0 AS Payments,
 sum(Status='Paid') AS PaidEvents,sum(Lag) AS ProcessingDays
 FROM Detail GROUP BY 1,2,3,4,5 ORDER BY 1,2,3,4,5""",
 ['PlanYear','Service','Facility','Plan','Region'],
 {'DeniedShare':'SUM([Denied]) / SUM([FinalClaims])',
  'PaidPerEvent':'IF SUM([PaidEvents]) > 0 THEN SUM([Payments]) / SUM([PaidEvents]) END',
  'MeanDays':'SUM([ProcessingDays]) / SUM([FinalClaims])'},
 {'Payments':money,'DeniedShare':rate,'PaidPerEvent':money,'MeanDays':dec})
source('Members',"""
 SELECT PlanYear,Plan,Region,AgeBand,count(*) AS Enrolled,sum(Months) AS Exposure,
 sum(Cost)/100.0 AS Payments,sum(Cost>=2500000) AS HighMembers,
 sum(CASE WHEN Cost>=2500000 THEN Cost ELSE 0 END)/100.0 AS HighPaid
 FROM MemberYear GROUP BY 1,2,3,4 ORDER BY 1,2,3,4""",
 ['PlanYear','Plan','Region','AgeBand'],
 {'SpendShare':'SUM([HighPaid]) / SUM([Payments])',
  'HighShare':'SUM([HighMembers]) / SUM([Enrolled])',
  'AgePMPM':'SUM([Payments]) / SUM([Exposure])'},
 {'HighPaid':money,'Payments':money,'SpendShare':rate,'HighShare':rate,'AgePMPM':money})


def sheet(title,source_name,dims,measure,color,line=False):
    name,defs,formulas,dimensions=sources[source_name]
    ws=E(worksheets,'worksheet',{'name':title})
    table=E(ws,'table')
    view=E(table,'view')
    E(E(view,'datasources'),'datasource',{'caption':source_name,'name':name})
    deps=E(view,'datasource-dependencies',{'datasource':name})
    for field in defs.values():
        deps.append(deepcopy(field))
    refs={}
    for k in dims+[measure]:
        dim=k in dimensions
        deriv,abbr=('None','none') if dim else (('User','usr') if k in formulas else ('Sum','sum'))
        inst='['+abbr+':'+k+':'+('nk' if dim else 'qk')+']'
        E(deps,'column-instance',{'column':'['+k+']','derivation':deriv,'name':inst,
                                 'pivot':'key','type':'nominal' if dim else 'quantitative'})
        refs[k]='['+name+'].'+inst
    E(view,'aggregation',{'value':'true'})
    E(table,'style')
    pane=E(E(table,'panes'),'pane')
    E(E(pane,'view'),'breakdown',{'value':'auto'})
    E(pane,'mark',{'class':'Line' if line else 'Bar'})
    if not line:
        E(E(pane,'encodings'),'text',{'column':refs[measure]})
    style=E(E(pane,'style'),'style-rule',{'element':'mark'})
    E(style,'format',{'attr':'color','value':color})
    if not line:
        E(style,'format',{'attr':'mark-labels-show','value':'true'})
    group=' / '.join(refs[k] for k in dims)
    if len(dims)>1:
        group='('+group+')'
    E(table,'rows').text=refs[measure] if line else group
    E(table,'cols').text=group if line else refs[measure]
    sheets[title]=ws
    return title


def board(title,items):
    dash=E(dashboards,'dashboard',{'name':title})
    E(dash,'style')
    E(dash,'size',{'maxwidth':'1280','minwidth':'1280','maxheight':'850','minheight':'850'})
    root=E(E(dash,'zones'),'zone',{'type':'layout-basic','id':'1','x':'0','y':'0','h':'100000','w':'100000'})
    win=E(windows,'window',{'class':'dashboard','name':title})
    vps=E(win,'viewpoints')
    for index,ws in enumerate(items):
        zone=E(root,'zone',{'id':str(index+2),'name':ws,'h':'49000','w':'49000',
                  'x':str(500+index%2*50000),'y':str(500+index//2*50000),'show-title':'true'})
        style=E(zone,'zone-style')
        E(style,'format',{'attr':'margin','value':'12'})
        E(E(vps,'viewpoint',{'name':ws}),'zoom',{'type':'entire-view'})
    E(win,'active',{'id':'-1'})
    E(win,'device-preview',{'width':'1280','height':'850'})


board('01 Plan performance',[
    sheet('Paid per member month','Population',['PlanYear'],'PaidPMPM',teal),
    sheet('Emergency visits per 1,000 member-years','Population',['Region','PlanYear'],'EDRate',rust),
    sheet('PMPM trend by service month','Population',['MonthLabel'],'PaidPMPM',blue,True),
    sheet('Plan payments by product','Population',['Plan','PlanYear'],'Payments',teal)])
board('02 Cost bridge',[
    sheet('Change in paid PMPM by service','Bridge',['Service'],'NetChange',rust),
    sheet('Current PMPM by service','Bridge',['Service'],'CurrentPMPM',teal),
    sheet('Effect of changing utilization','Bridge',['Service'],'UseEffect',blue),
    sheet('Effect of unit cost and mix','Bridge',['Service'],'PriceMixEffect',rust)])
board('03 Denial review',[
    sheet('Denial rate by service','Review',['Service','PlanYear'],'DeniedShare',rust),
    sheet('Authorization denials','Review',['Service','PlanYear'],'AuthDenied',blue),
    sheet('Denied claims by service','Review',['Service','PlanYear'],'Denied',teal),
    sheet('Average processing days','Review',['Service','PlanYear'],'MeanDays',blue)])
board('04 Member spending',[
    sheet('Paid PMPM by age','Members',['AgeBand','PlanYear'],'AgePMPM',teal),
    sheet('Members above the spending threshold','Members',['AgeBand','PlanYear'],'HighMembers',blue),
    sheet('High spend share of payments','Members',['AgeBand','PlanYear'],'SpendShare',rust),
    sheet('High spend share of members','Members',['AgeBand','PlanYear'],'HighShare',blue)])

for title in sheets:
    win=E(windows,'window',{'class':'worksheet','name':title})
    cards=E(win,'cards')
    for edge,groups in [('left',[['pages','filters','marks']]),('top',[['columns'],['rows'],['title']])]:
        outer=E(cards,'edge',{'name':edge})
        for g in groups:
            strip=E(outer,'strip',{'size':'160' if edge=='left' else '2147483647'})
            for card in g:
                E(strip,'card',{'type':card})
    E(E(win,'viewpoint'),'zoom',{'type':'entire-view'})
ET.indent(book)
file=HERE/'Claims.twb'
ET.ElementTree(book).write(file,encoding='utf-8',xml_declaration=True)
with zipfile.ZipFile(HERE/'Healthcare-Claims-Tableau.twbx','w',zipfile.ZIP_DEFLATED) as z:
    z.write(file,file.name)
    for name in sources:
        z.write(DATA/(name+'.csv'),'Data/'+name+'.csv')
with (HERE/'Calculations.md').open('w',encoding='utf-8') as f:
    f.write('# Tableau calculation reference\n\nUse each expression only with the specified source.\n')
    for label,(_,_,formulas,_) in sources.items():
        f.write('\n## '+label+'\n')
        for name,formula in formulas.items():
            f.write('\n**'+name+'**\n\n`'+formula+'`\n')
        if label=='Bridge':
            f.write('\nOne row per service. The SQL bridge in analysis.sql is fixed to all plans and regions. Use SUM for the dollar effects.\n')
db.close()
print('Created',file.name,len(sheets),'worksheets')
