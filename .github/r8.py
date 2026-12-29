import sys,re; sys.path.insert(0,'.github')
from gen import *
src=open('.github/r7.py').read().split("i=fe.index")[0].split("sys.path.insert(0,'.github')\n",1)[1]; exec(src)
def shard(b,id,n):
    b=re.sub(r"^  [\w-]+:\n    name: .*\n",f"  {id}:\n    name: {id} ${{{{ matrix.s }}}} ${{{{ matrix.r }}}}\n    strategy: {{fail-fast: false, matrix: {{s: [0, 1], r: {list(range(1,n+1))}}}}}\n",b)
    return b.replace("pytest tests/pg -q -n 4","pytest $(ls -S tests/pg/test_*.py | awk 'NR % 2 == ${{ matrix.s }}') -q -n 4")
li=block('lint')
L=f'''      - uses: actions/cache/WHAT@55cc8345863c7cc4c66a329aec7e433d2d1c52a9
        with: {{path: frontend/.eslintcache, key: "eslint-bench-${{{{ github.sha }}}}"}}
'''
R="      - run: npm run lint -- --cache --cache-strategy content\n        continue-on-error: true\n"
i=li.index("      # Soft check")
prime=re.sub(r"^  [\w-]+:\n    name: .*\n","  prime:\n    name: prime\n",li[:i])+R+L.replace('WHAT','save')
lc=var(li[:i]+L.replace('WHAT','restore')+R,'lint-cache',3).replace("    strategy:","    needs: prime\n    strategy:",1)
out(prime,var(fe,'fe-ts7',6),shard(pg,'pg-docker2',3),shard(q,'pg-native2',3),lc)
