import sys,re; sys.path.insert(0,'.github')
from gen import *
SP,V3,DEV=sys.argv[1:]
rd=lambda f:open(f,encoding='utf-8').read().replace('\r\n','\n')
def call(s,ref=None):
    s=re.sub(r'concurrency:\n  group:.*\n  cancel.*\n','',s).replace('  pull_request:\n','',1)
    if ref: s=re.sub(r"(      - uses: actions/checkout.*\n)(        with:\n)?",lambda m:m.group(1)+f"        with:\n          ref: {ref}\n",s)
    return s
def w(f,s): open('.github/workflows/'+f,'w',encoding='utf-8',newline='').write(s)
w('ab-old.yml',call(rd(SP+'/dev.yml'),DEV)); w('ab-mid.yml',call(rd(SP+'/v3.yml'),V3)); w('ab-new.yml',call(C))
def plant(k,id,cmd):
    j=re.sub(r"^  [\w-]+:\n    name: .*\n",f"  {id}:\n    name: MUST FAIL {id}\n",block(k)); m=re.search(r"      - uses: actions/checkout.*\n",j)
    return j[:m.end()]+"      - working-directory: .\n        run: |\n          "+cmd+"\n"+j[m.end():]
v=plant('frontend','typeerror',"echo 'export const planted = (1 as number).nope' >> frontend/src/utils/compareScore.ts")
v+=plant('frontend','unused-var',"echo 'const unusedPlanted = 1' >> frontend/src/App.tsx")
v+=plant('frontend','vite-config-type',"echo 'const n: number = \"x\"; export { n }' >> frontend/vite.config.ts")
v+=plant('frontend','selftest',"sed -i '1i throw new Error(\"planted\")' frontend/src/utils/compareScore.selftest.ts")
v+=plant('frontend','lock-mismatch',"sed -i 's/\"react\": /\"left-pad\": \"^1.3.0\", \"react\": /' frontend/package.json")
w('ab-neg.yml',"name: neg\non:\n  workflow_call:\npermissions:\n  contents: read\njobs:\n"+v)
o="  new0:\n    uses: ./.github/workflows/ab-new.yml\n"; prev=['new0']
for i in range(1,11):
    a='mid' if i<=5 else 'old'
    for x in(a,'new'): o+=f"  {x}{i}:\n    uses: ./.github/workflows/ab-{x}.yml\n    needs: [{', '.join(prev)}]\n    if: ${{{{ !cancelled() }}}}\n"
    prev=[f'{a}{i}',f'new{i}']
o+="  neg:\n    uses: ./.github/workflows/ab-neg.yml\n    needs: [old10, new10]\n    if: ${{ !cancelled() }}\n"
out(o)
