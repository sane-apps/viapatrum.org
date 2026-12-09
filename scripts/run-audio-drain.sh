#!/bin/bash
# Narration on Cloudflare (owner 2026-10-03: "we have cloudflare path", not the
# Mini CPU). launchd com.saneapps.fathers-audio-next runs this every 15 min;
# build_audio.py --drain holds the narrator lock, so runs never overlap, and
# re-reads every stale or missing file back to back. Each work keeps its own
# recorded narrator and quote voice; NEW works get Aura-2 arcas + mars (owner
# 2026-10-09). Nothing is re-voiced to match the defaults.
# It waits while a ship runs. Exit (exec passes it to launchd): 0 all read,
# 75 another narrator holds the lock, 1 narrator blocked or an item failed.
set -u
# portable (sane-local, 8 Dec 2026): runs on Linux or macOS; interpreter overridable with NARRATION_PY
export PATH="/opt/homebrew/opt/node@24/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
set -a; source "$HOME/.config/nv/env" >/dev/null 2>&1; set +a
export KOKORO_ENGINE=cf-worker CF_TTS_WORKERS=12  # 2026-10-03: narration runs in the viapatrum-narrator Worker, mp3s go straight to R2
# Bible quotations read by a second voice (owner approved 2026-10-03). Default
# for new works: mars narrating quotes beside the arcas narrator (owner 2026-10-09).
export CF_TTS_SPEAKER=arcas CF_TTS_QUOTE_VOICE=mars
# Re-voice every audiobook into the current voice, whole works at a time, after
# new books and changed text (decided 2026-10-07 at the owner's request: "the
# spend is fine"). Capped per day in dollars; build_audio.py keeps the ledger.
# AUDIO_REVOICE off (2026-10-09): voice rule, one narrator + one quote voice per work, no
# site-wide voice; build_audio.py keeps each work in its own recorded voices. Set to 1 only
# on the owner word to re-read mixed works whole.
export AUDIO_REVOICE=0 REVOICE_USD_PER_DAY=150
# Vendor SOP: cf_tts needs a smoked receipt (< 4 h); refresh after 3 h.
RECEIPTS="$HOME/SaneApps/infra/SaneProcess/outputs/llm-api-research"
R=$(ls -t "$RECEIPTS"/*-cf-_cf_deepgram_aura-2-en.json 2>/dev/null | head -1)
if [ -z "$R" ] || [ $(( $(date +%s) - $(stat -c %Y "$R" 2>/dev/null || stat -f %m "$R") )) -ge 10800 ]; then
  timeout 300 ruby "$HOME/SaneApps/infra/SaneProcess/scripts/llm_api_research_gate.rb" --provider cf \
    --model @cf/deepgram/aura-2-en --kind tts --purpose tts-render --notes "build_audio --drain via cf_tts" --smoke >/dev/null 2>&1
  R=$(ls -t "$RECEIPTS"/*-cf-_cf_deepgram_aura-2-en.json 2>/dev/null | head -1)
fi
export SANE_LLM_API_RECEIPT="$R"
# Named caller (owner 9 Nov 2026: "we just need to be wise and careful ... speed isnt priority accuracy and
# cost are ... run daily jobs in efficent ways so it fills in over time"). The name lets the owner's
# ~/.sane/CLOUDFLARE_AI_ALLOW lines lift CLOUDFLARE_AI_OFF for this job only (spend_guard and llm_vendor_gate);
# NARRATION_USD_PER_DAY caps what the drain speaks each day (build_audio.py), under spend_guard's own caps.
export SANE_CF_CALLER=fathers-audio-next NARRATION_USD_PER_DAY="${NARRATION_USD_PER_DAY:-5}"
# Daily spending cap shared with the lanes (translations scripts/spend_guard.py,
# owner 2026-10-14). Over it, or usage unread, narration waits a tick.
if ! timeout 120 python3 "$HOME/SaneApps/clients/translations/scripts/spend_guard.py" check --caller "$SANE_CF_CALLER" >/dev/null; then
  echo "$(date -Iseconds) audio drain: waiting, $(python3 "$HOME/SaneApps/clients/translations/scripts/spend_guard.py" status)"
  exit 0
fi
cd "$HOME/SaneApps/websites/viapatrum.org" || exit 1
exec /usr/bin/nice -n 10 "${NARRATION_PY:-$HOME/Models/kokoro/.venv/bin/python}" scripts/build_audio.py --drain
