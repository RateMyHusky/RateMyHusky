import sys,re; sys.path.insert(0,'.github')
from gen import *
U,H,TS=sys.argv[1:4]
CR="actions/cache/restore@55cc8345863c7cc4c66a329aec7e433d2d1c52a9"; CS=CR.replace('restore','save')
be,pg,fe=map(block,('backend','backend-pg','frontend'))
NEED=lambda v:v.replace("    strategy:","    needs: [pvenv, pts]\n    strategy:",1)
# python venv with bytecode
K="key: \"venv-${{ runner.os }}-3.13-${{ hashFiles('backend/requirements.txt','backend/requirements-dev.txt') }}\""
inst="      - uses: ./.github/actions/setup-uv\n      - run: uv pip install --system -r requirements.txt -r requirements-dev.txt\n"
rest=f'''      - uses: {CR}
        with: {{path: /home/runner/venv, {K}, fail-on-cache-miss: true}}
      - run: echo /home/runner/venv/bin >> $GITHUB_PATH; echo VIRTUAL_ENV=/home/runner/venv >> $GITHUB_ENV
'''
pvenv=re.sub(r"^  [\w-]+:\n    name: .*\n","  pvenv:\n    name: pvenv\n",be[:be.index("      - run: uv pip")])+f'''      - run: uv venv /home/runner/venv && VIRTUAL_ENV=/home/runner/venv uv pip install --compile-bytecode -r requirements.txt -r requirements-dev.txt && du -sm /home/runner/venv
      - uses: {CS}
        with: {{path: /home/runner/venv, {K}}}
'''
be2=sub(be,inst,rest)
i=pg.index("      # A plain `docker run`"); j=pg.index("      - uses: actions/checkout"); q=pg[:i]+f'''      - name: Start native
        working-directory: .
        run: |
          cat > /tmp/start-pg.sh <<'X'
          set -e
          curl -sSfL -o /tmp/pgvector.deb {U}
          echo "{H}  /tmp/pgvector.deb" | sha256sum -c -
          sudo dpkg -i --force-depends /tmp/pgvector.deb
          sudo pg_createcluster 16 ci --locale en_US.UTF-8 -p 5432 -o fsync=off -o synchronous_commit=off -o full_page_writes=off --start -- --no-sync
          sudo -u postgres psql -p 5432 -c "ALTER USER postgres PASSWORD 'test'"
          touch /tmp/pg-ready
          X
          nohup bash /tmp/start-pg.sh > /tmp/pg.log 2>&1 &
'''+pg[j:]
i=q.index("      # While the image is still"); j=q.index("      # One worker per core")
q=q[:i]+'''      - name: wait pg
        run: for i in $(seq 1 120); do [ -f /tmp/pg-ready ] && exit 0; sleep 0.25; done; cat /tmp/pg.log; exit 1
'''+q[j:]
q2=sub(q,inst,rest)
i=fe.index("      # The selftests run during"); j=fe.index("      # Inline script hashes")
def bld(tsc,pre=''): return pre+f'''      - name: Build
        env: {{SITEMAP_API_URL: 'http://127.0.0.1:9'}}
        run: |
          npm run sitemap
          (set -e; s=$(date +%s.%N); {tsc}; echo "TSC $(echo "$(date +%s.%N)-$s"|bc)"; for t in routes compare wheel rate signout profile ga; do npm run "test:$t"; done) > /tmp/checks.log 2>&1 &
          c=$!; failed=0
          npx vite build || failed=1
          wait $c || failed=1
          cat /tmp/checks.log; exit $failed
'''
TK="key: \"tsb-${{ hashFiles('frontend/package-lock.json','frontend/tsconfig*.json') }}\""
pts=re.sub(r"^  [\w-]+:\n    name: .*\n","  pts:\n    name: pts\n",fe[:i])+f'''      - run: npx tsc -b && ls -la node_modules/.tmp && echo "// touched" >> src/App.tsx
      - uses: {CS}
        with: {{path: frontend/node_modules/.tmp, {TK}}}
'''
inc=fe[:i]+bld("npx tsc -b",f'''      - uses: {CR}
        with: {{path: frontend/node_modules/.tmp, {TK}, fail-on-cache-miss: true}}
      - run: echo "// touched" >> src/App.tsx
''')+fe[j:]
go=fe[:i]+bld("/tmp/ts7/node_modules/.bin/tsc -b",f'''      - name: ts7
        run: mkdir /tmp/ts7 && cd /tmp/ts7 && npm i --no-audit --no-fund typescript@{TS}
''')+fe[j:]
out(pvenv,pts,*map(NEED,(var(be2,'be-venv',5),var(q,'pg-nativebg',4),var(q2,'pg-nativevenv',4),var(inc,'fe-tscinc',4),*( [var(go,'fe-ts7',3)] if TS!='none' else []))))
