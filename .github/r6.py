import sys; sys.path.insert(0,'.github')
from gen import *
arm=lambda b:b.replace('runs-on: ubuntu-24.04','runs-on: ubuntu-24.04-arm').replace('actions/setup-uv\n','actions/setup-uv-arm\n')
be,pg,fe,li=map(block,('backend','backend-pg','frontend','lint'))
if sys.argv[1]=='a': out(var(be,'be-x86',5),var(arm(be),'be-arm',5),var(arm(pg),'pg-arm',5),var(li,'prime-x86',1),var(arm(li),'prime-arm',1))
else: out(var(fe,'fe-x86',5),var(arm(fe),'fe-arm',5),var(li,'lint-x86',5),var(arm(li),'lint-arm',5))
