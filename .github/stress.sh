# stress.sh LABEL N ARGS...: N cold runs of tests/pg, each on a new server
L=$1; N=$2; shift 2
export PG_TEST_URL='postgresql://postgres:test@localhost:5432/postgres?sslmode=require'
( while sleep 5; do docker exec pg psql -U postgres -Atc "select now()::time(0), datname, state, wait_event_type, wait_event, now()-query_start, pg_blocking_pids(pid), left(query,120) from pg_stat_activity where datname like 'rmh_test%' and state<>'idle' and now()-xact_start > interval '10 s'" 2>/dev/null | sed 's/^/STUCK /'; done ) &
w=$!
for i in $(seq 1 $N); do
  docker rm -f pg >/dev/null 2>&1; sync; echo 3 | sudo tee /proc/sys/vm/drop_caches >/dev/null
  docker run -d --name pg -p 5432:5432 -e POSTGRES_PASSWORD=test pgvector/pgvector:pg16 -c ssl=on -c ssl_cert_file=/etc/ssl/certs/ssl-cert-snakeoil.pem -c ssl_key_file=/etc/ssl/private/ssl-cert-snakeoil.key -c fsync=off -c synchronous_commit=off -c full_page_writes=off >/dev/null 2>&1
  until pg_isready -q -h localhost -p 5432 -U postgres; do sleep 0.2; done
  a=$(date +%s); rc=0
  python -m pytest tests/pg -q -o faulthandler_timeout=20 --durations=3 "$@" > /tmp/o 2>&1 || rc=$?
  d=$(( $(date +%s)-a )); echo "RUN $L $d rc=$rc $(grep -oE '([0-9]+ failed, )?[0-9]+ passed' /tmp/o | tail -1)"
  if [ $d -gt 30 ] || [ $rc != 0 ]; then echo "SLOW $L"; sed 's/^/SLOWLOG /' /tmp/o | head -250; docker logs pg 2>&1 | tail -40 | sed 's/^/PGLOG /'; fi
done
kill $w
