# fetch all job logs of run $1 into dir $2
mkdir -p "$2"; gh api "repos/RateMyHusky/RateMyHusky/actions/runs/$1/jobs?per_page=100" --jq '.jobs[].id' | tr -d '\r' | xargs -P 8 -I{} sh -c "gh api repos/RateMyHusky/RateMyHusky/actions/jobs/{}/logs > '$2/{}.txt'"
