#!/bin/bash
# Known-answer tests for run-kokoro-site-drain.sh: how many passes it starts, with a stand-in for the narrator.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
T="$(mktemp -d "$HOME/SaneApps/outputs/recurring-agents/drain-test.XXXXXX")"
fail=0; pass=0
check() { if eval "$2"; then pass=$((pass+1)); echo "ok   $1"; else fail=$((fail+1)); echo "FAIL $1"; fi; }
# The stand-in counts its calls and exits with the code listed for that call in CODES (default 0).
cat > "$T/py" <<'S'
#!/bin/bash
n=$(( $(cat "$COUNT" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$COUNT"
code=$(echo "${CODES:-}" | cut -d, -f"$n"); exit "${code:-0}"
S
chmod +x "$T/py"
run() { COUNT="$T/count" NARRATION_PY="$T/py" NARRATION_IDLE_S=0 bash "$HERE/run-kokoro-site-drain.sh" >/dev/null 2>&1; }

rm -f "$T/count"; NARRATION_HOUR=2 run; rc=$?
check "at 2 AM with nothing failing it keeps starting passes, up to twelve" "[ $rc -eq 0 ] && [ \"\$(cat $T/count)\" = 12 ]"
rm -f "$T/count"; NARRATION_HOUR=6 run; rc=$?
check "after 6 AM one pass and no more" "[ $rc -eq 0 ] && [ \"\$(cat $T/count)\" = 1 ]"
rm -f "$T/count"; NARRATION_HOUR=23 CODES="0,0,75" run; rc=$?
check "a pass that finds the narrator lock held ends the job with 75" "[ $rc -eq 75 ] && [ \"\$(cat $T/count)\" = 3 ]"
rm -f "$T/count"; NARRATION_HOUR=23 CODES="1" run; rc=$?
check "a failing first pass ends the job with its code" "[ $rc -eq 1 ] && [ \"\$(cat $T/count)\" = 1 ]"
rm -f "$T/count"; NARRATION_HOUR=14 run; rc=$?
check "in the daytime one pass and no more" "[ $rc -eq 0 ] && [ \"\$(cat $T/count)\" = 1 ]"

rm -f "$T/count"; VP_SPARE_PASS=1 NARRATION_HOUR=23 run; rc=$?
check "idle mode sleeps after one pass at night" "[ $rc -eq 0 ] && [ $(cat $T/count) = 1 ]"

echo "$pass passed, $fail failed"
trash "$T" 2>/dev/null || true
[ "$fail" -eq 0 ]
