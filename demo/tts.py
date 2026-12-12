#!/usr/bin/env python3
"""Narration via edge-tts (voice en-US-AndrewNeural), one MP3 per beat, with word timings for captions and for the
moments the picture changes. Refuses a total over 59 s: the demo has to stay under a minute.

  demo/.venv/bin/python demo/tts.py        (python3 -m venv demo/.venv && demo/.venv/bin/pip install edge-tts==7.4.2)
"""
import asyncio
import json
import pathlib
import subprocess
import sys

DEMO = pathlib.Path(__file__).resolve().parent
OUT = DEMO / "out" / "audio"
VOICE = "en-US-AndrewNeural"
LEAD_S, GAP_S, LIMIT_S = 0.35, 0.45, 59.0


def beats():
    return json.loads(subprocess.check_output([sys.executable, str(DEMO / "script.py")], text=True))


def duration_s(mp3):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp3)], text=True)
    return float(out.strip())


async def synth(text, mp3, rate):
    import edge_tts
    words = []
    com = edge_tts.Communicate(text, VOICE, rate=rate, boundary="WordBoundary")
    with mp3.open("wb") as f:
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"start": chunk["offset"] / 1e7, "end": (chunk["offset"] + chunk["duration"]) / 1e7, "text": chunk["text"]})
    return words


async def render(rate):
    OUT.mkdir(parents=True, exist_ok=True)
    index, t = [], 0.0
    for b in beats():
        mp3 = OUT / f"{b['id']}.mp3"
        for attempt in range(3):
            try:
                words = await synth(b["text"], mp3, rate)
                break
            except Exception as e:  # network hiccup: retry, then fail loudly
                if attempt == 2:
                    raise
                print(f"  {b['id']}: {e!r}; retrying", file=sys.stderr)
                await asyncio.sleep(2 * (attempt + 1))
        audio = duration_s(mp3)
        seg = max(LEAD_S + audio + GAP_S, b["minVisualS"])
        index.append({"id": b["id"], "text": b["text"], "mp3": mp3.name, "startS": round(t, 3), "leadS": LEAD_S,
                      "audioS": round(audio, 3), "segmentS": round(seg, 3), "rate": rate, "words": words})
        print(f"  {b['id']}: {audio:5.2f}s speech -> {seg:5.2f}s ({len(words)} words)")
        t += seg
    return index, t


def main():
    for rate in ("+0%", "+5%", "+10%"):
        index, total = asyncio.run(render(rate))
        print(f"total {total:.1f}s at {rate} (limit {LIMIT_S:.0f}s)")
        if total <= LIMIT_S:
            (OUT / "index.json").write_text(json.dumps(index, indent=1))
            print("wrote", OUT / "index.json")
            return
    sys.exit("still over a minute at +10%: shorten the narration in demo/script.py")


if __name__ == "__main__":
    main()
