# t NAME CMD...: run, print one BENCH line, show the failures
t() { local n=$1; shift; local a=$(date +%s.%N) rc=0; "$@" > /tmp/o 2>&1 || rc=$?; echo "BENCH|$n|$(echo "$(date +%s.%N)-$a"|bc)|rc=$rc|$(grep -E ' passed|Installed|built in' /tmp/o | tail -1)"; [ $rc = 0 ] || { echo "BENCHFAIL $n"; grep -E '^(FAILED|ERROR|E  )' /tmp/o | head -20 | sed 's/^/BENCHFAIL /'; tail -60 /tmp/o; }; }
