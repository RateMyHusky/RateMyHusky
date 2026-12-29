import re
H="name: CI speed bench 2\non:\n  push:\n    branches: [ci-speed-bench-2]\npermissions:\n  contents: read\njobs:\n"
C=open('.github/workflows/ci.yml',encoding='utf-8').read().replace('\r\n','\n')
def block(k): return re.search(rf"^  {k}:\n(?:(?:    .*|\s*)\n)+",C,re.M).group(0)
def var(b,id,n=5):
    return re.sub(r"^  [\w-]+:\n    name: .*\n",f"  {id}:\n    name: {id} ${{{{ matrix.r }}}}\n    strategy: {{fail-fast: false, matrix: {{r: {list(range(1,n+1))}}}}}\n",b)
def sub(s,a,b):
    assert s.count(a)==1,(s.count(a),a); return s.replace(a,b)
def out(*v): open('.github/workflows/bench2.yml','w',encoding='utf-8',newline='').write(H+''.join(v))
