import sys; sys.path.insert(0,'.github')
from gen import *
U,H=sys.argv[1:]
p=block('backend-pg')
i=p.index("      # A plain `docker run`"); j=p.index("      - uses: actions/checkout"); q=p[:i]+p[j:]
i=q.index("      # While the image is still"); j=q.index("      # One worker per core")
env=q[q.index("        env:\n          PG_TEST"):]
native=f'''      - name: Start native
        run: |
          curl -sSfL -o /tmp/pgvector.deb {U}
          echo "{H}  /tmp/pgvector.deb" | sha256sum -c -
          sudo dpkg -i --force-depends /tmp/pgvector.deb > /dev/null
          sudo pg_createcluster 16 ci --locale en_US.UTF-8 -p 5432 -o fsync=off -o synchronous_commit=off -o full_page_writes=off --start
          sudo -u postgres psql -p 5432 -qc "ALTER USER postgres PASSWORD 'test'"
'''
info='''      - run: psql "$PG_TEST_URL" -Atc "select 'IDENT '||version(), datcollate, (select default_version from pg_available_extensions where name='vector'), current_setting('ssl') from pg_database where datname='postgres'"
'''+env
q=q[:i]+native+info+q[j:]
f=block('frontend'); i=f.index("      # The selftests run during"); base=f[:i]
b='''      - name: vite only
        run: npx vite build && ls dist/assets | wc -l && du -sb dist/assets
'''
up='''      - name: upgrade
        run: |
          npm i -D vite@8 @vitejs/plugin-react@6 @rolldown/plugin-babel --legacy-peer-deps --no-audit > /dev/null
          cat > vite.config.ts <<'X'
          import { defineConfig } from 'vite'
          import react, { reactCompilerPreset } from '@vitejs/plugin-react'
          import babel from '@rolldown/plugin-babel'
          export default defineConfig({ plugins: [react(), babel({ presets: [reactCompilerPreset()] })] })
          X
          sync; echo 3 | sudo tee /proc/sys/vm/drop_caches
'''
tsc='''      - name: tsc only
        run: npx tsc -b
'''
out(var(p.rstrip()+'\n'+info,'pg-docker',5),var(q,'pg-native',6),var(base+tsc+b,'fe-vite7',4),var(base+up+b,'fe-vite8',4))
