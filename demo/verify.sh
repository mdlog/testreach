#!/usr/bin/env bash
# Final checks on the rendered demo. Exit non-zero on the first failure.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
MP4=out/testreach-demo.mp4
echo "1. streams and duration (under a minute)"
ffprobe -v error -show_entries stream=codec_type,codec_name,width,height,r_frame_rate:format=duration -of csv=p=0 "$MP4"
dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$MP4")
python3 -c "import sys; d=float('$dur'); print(f'   {d:.1f}s'); sys.exit(0 if d < 60 else 1)"
echo "2. caption cue counts (ass == srt)"
python3 - <<'PY'
import sys
a = open("out/captions.ass").read().count(",Cap,")
b = open("out/testreach-demo.srt").read().count("-->")
print(f"   ass={a} srt={b}"); sys.exit(0 if a == b and a > 0 else 1)
PY
echo "3. the narration was rendered from the current take and scores"
python3 - <<'PY'
import json, subprocess, sys
now = {b["id"]: b["text"] for b in json.loads(subprocess.check_output([sys.executable, "script.py"], text=True))}
said = {b["id"]: b["text"] for b in json.load(open("out/audio/index.json"))}
bad = [i for i in now if now[i] != said.get(i)]
print("   ", "ok" if not bad else f"narration is stale for {bad}: re-run tts.py"); sys.exit(1 if bad else 0)
PY
echo "4. the take is a real run on record"
python3 - <<'PY'
import json, sys
t = json.load(open("take.json"))
ok = bool(t.get("id")) and t["id"].lower() != "mock" and t["usage"]["prompt_tokens"] > 1_700_000
print(f"    id {t['id'][:24]}…  prompt_tokens {t['usage']['prompt_tokens']:,}  at {t['ts']}"); sys.exit(0 if ok else 1)
PY
echo "5. final scores, or the video says DRAFT"
python3 script.py --check || echo "   NOT FINAL: the video carries the DRAFT chip; do not post it"
echo "6. nothing large staged"
git -C .. status --short | grep -E "\.(mp4|webm|mp3|png|srt)$" && { echo "   media staged!"; exit 1; } || echo "   ok"
echo "checks done"
