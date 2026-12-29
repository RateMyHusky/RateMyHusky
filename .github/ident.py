import sys,glob,collections,xml.etree.ElementTree as E
def load(d):
    c=collections.Counter()
    for f in glob.glob(d+'/*.xml'):
        for t in E.parse(f).iter('testcase'):
            n=(t.get('classname') or '')+'::'+t.get('name'); o=next((x.tag for x in t if x.tag in('skipped','failure','error')),'passed'); c[n,o]+=1
    return c
a,b=load(sys.argv[1]),load(sys.argv[2]); x=sys.argv[3]=='nopg'
if x: a=collections.Counter({k:v for k,v in a.items() if '.pg.' not in k[0] and not k[0].startswith('tests.pg')})
print('IDENT',sys.argv[3],'old',sum(a.values()),'new',sum(b.values()),dict(collections.Counter(k[1] for k in b.elements())),'only-old',len(a-b),'only-new',len(b-a),list((a-b))[:3],list((b-a))[:3]); sys.exit(a!=b)
