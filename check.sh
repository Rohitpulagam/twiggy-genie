#!/usr/bin/env bash
# Uses fresh SQLite unless a dedicated PostgreSQL test database is supplied.
set -euo pipefail
cd "$(dirname "$0")"
export BASE_URL=http://127.0.0.1:8000
unset GEMINI_API_KEY DATABASE_URL
unset ALL_PROXY all_proxy HTTP_PROXY HTTPS_PROXY http_proxy https_proxy
export NO_PROXY=localhost,127.0.0.1
export no_proxy="$NO_PROXY"
mkdir -p .checks
work=$(mktemp -d)
export DB_FILE="$work/test.db"
cleanup(){
  if [[ -n "${pid:-}" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" || true; fi
  rm -rf "$work"
}
trap cleanup EXIT
if [[ -n "${TEST_DATABASE_URL:-}" ]]; then
  export DATABASE_URL="$TEST_DATABASE_URL"
  python - <<'PY'
import os,psycopg
with psycopg.connect(os.environ['DATABASE_URL']) as db:
    if not db.info.dbname.endswith(('_test','_ci')):
        raise SystemExit('Use a dedicated database ending in _test or _ci')
PY
fi
python -m pip check
python verify.py
python build.py
fail=0
suite(){
  local name=$1
  shift
  if "$@" >".checks/$name.log" 2>&1; then
    echo "PASS $name"
  else
    fail=1
    echo "FAIL $name"
    tail -16 ".checks/$name.log"
  fi
}
for test in test_migration test_upgrade test_policy test_gemini_status test_provider_contract test_restart;do suite "$test" python "$test.py"; done
python store.py
python store.py
coverage erase
coverage run -m uvicorn api.index:app --host 127.0.0.1 --port 8000 >.checks/server.log 2>&1 &
pid=$!
for attempt in {1..30}; do
  kill -0 "$pid" || exit 1
  if curl -fsS "$BASE_URL/health/ready" >.checks/ready.json 2>/dev/null; then break; fi
  sleep 1
done
kill -0 "$pid"
python -c 'import json; assert json.load(open(".checks/ready.json"))["records"]==3120'
python test_tracking.py > .checks/tracking.log 2>&1 &
tracker=$!
for check in smoke test_auth test_dialogue test_chat test_extended test_allergen_phrases test_cart_constraints test_atomic_cart test_chat_safety test_quotes_undo test_safety test_mcp test_catalogue test_ui test_checkout_ui; do
  suite "$check" python "$check.py"
done
suite official env EVAL_OUTPUT=.checks/results.json python evaluate.py
suite extended python eval_extended.py
if wait "$tracker";then echo "PASS tracking"; else echo "FAIL tracking";fail=1;fi
kill -INT "$pid" || true
wait "$pid" || true
unset pid
suite coverage coverage report
suite quality python -c 'import json; s=json.load(open(".checks/results.json"))["summary"]; assert s["total"]==40 and not s["errors"] and not s["violations"] and s["passed"]>=34; x=json.load(open("reports/extended.json"))["summary"]; assert x["cases"]>=150 and not x["violations"] and x["rate"]>=0.95'
exit "$fail"
