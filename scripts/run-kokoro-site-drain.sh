#!/bin/bash
# Website narration for NEW works on local Kokoro (owner 9 Nov 2026: "Kokoro for all new work").
# launchd com.saneapps.fathers-audio-kokoro runs this inside night_window.py (22:00-07:00).
# The cloud drain (run-audio-drain.sh, com.saneapps.fathers-audio-next) re-reads only changed
# passages of works already recorded since 12 Nov 2026 (65015a18); it never starts a work that
# has no audio. This lane is the route for those works: build_audio.py --drain on the local
# torch engine (default Kokoro voice bm_daniel; on the local path quotations keep the narrator
# voice, and each work keeps that voice for its whole life). Repairs of recorded works stay
# with the cloud drain in each work's own voice; AUDIO_REVOICE stays off here too.
# Safety already inside build_audio.drain(): the narrator lock is shared with the cloud drain
# (the two never speak at once; the loser exits 75 and launchd retries), and every item first
# checks memory pressure, heat and a running ship, so this lane waits out load from the recert
# lanes and the YouTube Kokoro queue instead of piling on (owner: never run Kokoro beside
# other heavy work; narration at night only, 3 Nov 2026).
# Local synthesis costs $0: no spend_guard, no vendor receipt, and NARRATION_USD_PER_DAY is
# deliberately unset so the cloud drain's spent daily cap can never block local work.
set -u
# portable (sane-local, 8 Dec 2026): runs on Linux or macOS; interpreter overridable with NARRATION_PY
export PATH="/opt/homebrew/opt/node@24/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
set -a; source "$HOME/.config/nv/env" >/dev/null 2>&1; set +a
# 7 Dec 2026 (agy): Prefer Beelink SER8 sane-kokoro (:11436, 4x2 kokoro-onnx, 9.4x RT, 0.167 dB parity)
# over the direct Gigabit cable so the 8 GB Mini never swaps; fall back to local torch/cpu only if Beelink is unreachable.
if [ -z "${KOKORO_ENGINE:-}" ]; then
  if curl -fsS --max-time 2 http://127.0.0.1:11436/health >/dev/null 2>&1 || curl -fsS --max-time 2 http://10.77.0.2:11436/health >/dev/null 2>&1 || curl -fsS --max-time 2 http://100.125.21.57:11436/health >/dev/null 2>&1; then
    export KOKORO_ENGINE=sane-local
    export SANE_LOCAL_KOKORO_WORKERS="${SANE_LOCAL_KOKORO_WORKERS:-4}"
  else
    export KOKORO_ENGINE=torch KOKORO_DEVICE=cpu
  fi
fi
export AUDIO_REVOICE=0
unset NARRATION_USD_PER_DAY DRAIN_NEW_WORKS_CLOUD CF_TTS_SPEAKER CF_TTS_QUOTE_VOICE CF_TTS_WORKERS SANE_CF_CALLER
cd "$HOME/SaneApps/websites/viapatrum.org" || exit 1
# More than one pass a night (26 Nov 2026). build_audio.drain() works for three hours and ends; night_window.py then
# ended too, and launchd restarts this job only after a failure. On 24-25 and 25-26 Nov the pass read new audiobooks,
# ended at 4:27 AM and 3:02 AM, and the long re-read waiting behind them (Le Blanc, about 5,400 sentences left) got
# no time on either night. Now another pass starts while the night lasts. A pass that fails still ends the job with
# its own exit code (75 when the cloud drain holds the narrator lock: launchd retries, as before). night_window.py
# stops everything at 7 AM. NARRATION_PY, NARRATION_HOUR and NARRATION_IDLE_S exist for the test.
PY="${NARRATION_PY:-$HOME/Models/kokoro/.venv/bin/python}"
for pass in 1 2 3 4 5 6 7 8 9 10 11 12; do
  started=$(date +%s)
  /usr/bin/nice -n 10 "$PY" scripts/build_audio.py --drain
  rc=$?
  [ "$rc" -eq 0 ] || exit "$rc"
  if [ "${VP_SPARE_PASS:-0}" = 1 ]; then exit 0; fi
  hour="${NARRATION_HOUR:-$(date +%-H)}"
  # Night is 22:00 to 07:00. No new pass after 6 AM: it would be cut off before it finished a sentence batch.
  if [ "$hour" -ge 6 ] && [ "$hour" -lt 22 ]; then exit 0; fi
  # A pass that ended within five minutes had nothing to read: look again in twenty minutes, not at once.
  if [ $(( $(date +%s) - started )) -lt 300 ]; then sleep "${NARRATION_IDLE_S:-1200}"; fi
done
exit 0
