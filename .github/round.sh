# commit, push, wait, print per-variant job seconds and pytest counts
git add -A 2>/dev/null; git commit -qm "$1"; git push -q; R=RateMyHusky/RateMyHusky; id=; for _ in $(seq 20); do sleep 3; id=$(gh run list -R $R --workflow bench2.yml --commit $(git rev-parse HEAD) -L1 --json databaseId --jq '.[0].databaseId // empty'); [ -n "$id" ] && break; done; [ -n "$id" ] || { echo "no run started"; exit 1; }; echo "run $id"; timeout 200 gh run watch $id -R $R --interval 4 >/dev/null 2>&1
gh api "repos/$R/actions/runs/$id/jobs?per_page=100" > /tmp/j.json
python - "$(cygpath -m /tmp/j.json)" <<'P'
import json,sys,statistics as s,collections
from datetime import datetime as D
p=lambda x:D.fromisoformat(x.replace('Z','+00:00')); J=collections.defaultdict(list);T=collections.defaultdict(lambda:collections.defaultdict(list));F=collections.Counter()
for j in json.load(open(sys.argv[1]))['jobs']:
    k=j['name'].split(' ')[0]; F[k]+=j['conclusion']!='success'; J[k].append((p(j['completed_at'])-p(j['started_at'])).seconds)
    for x in j['steps']:
        if x['completed_at'] and x['started_at']: T[k][x['name'][:50]].append((p(x['completed_at'])-p(x['started_at'])).seconds)
for k,v in sorted(J.items()):
    print(f"{k:12} median {s.median(v)} {sorted(v)} failed={F[k]} | "+"; ".join(f"{n}={s.median(a)}" for n,a in T[k].items() if s.median(a)>=2))
P
python -c "import json,sys;[print(j['id'],j['name'].split(' ')[0]) for j in json.load(open(sys.argv[1]))['jobs']]" "$(cygpath -m /tmp/j.json)" | tr -d '\r' | xargs -P 8 -L1 sh -c 'gh api repos/RateMyHusky/RateMyHusky/actions/jobs/$0/logs | grep -oE "([0-9]+ failed, )?[0-9]+ passed(, [0-9]+ skipped)?|FAILED .*" | sed "s/^/$1 /"' 2>/dev/null | sort | uniq -c
