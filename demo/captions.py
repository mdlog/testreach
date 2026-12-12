#!/usr/bin/env python3
"""Burned-in captions (ASS) and the upload SRT, from the edge-tts word timings in out/audio/index.json.
Each word's spelling and punctuation come from the narration text, so cues end where sentences end."""
import json
import pathlib

DEMO = pathlib.Path(__file__).resolve().parent
OUT = DEMO / "out"


def _norm(t):
    return "".join(ch for ch in t.lower() if ch.isalnum())


def attach_punctuation(words, text):
    """edge-tts word boundaries carry no punctuation; take each spoken word's
    spelling from the narration text so cues can end where sentences end.
    A text token that covers several spoken words (Meta-Agent, nav()) absorbs
    them: the first keeps the token, the rest are merged into it."""
    toks = []
    for t in text.split():
        if _norm(t):
            toks.append(t)
        elif toks:  # a bare dash or ellipsis stays with the word before it
            toks[-1] += " " + t
    out, j, remainder = [], 0, ""
    for w in words:
        nw = _norm(w["text"])
        if remainder and remainder.startswith(nw):
            remainder = remainder[len(nw):]
            out[-1]["end"] = w["end"]
            continue
        remainder = ""
        k = next((j + d for d in range(4) if j + d < len(toks) and (_norm(toks[j + d]) == nw or _norm(toks[j + d]).startswith(nw))), None)
        if k is None:
            out.append(dict(w))
            continue
        out.append({**w, "text": toks[k]})
        remainder = _norm(toks[k])[len(nw):]
        j = k + 1
    return out


def _flush(lines, start, end, out):
    if lines:
        out.append({"start": start, "end": end, "text": "\\N".join(lines)})


def cues(words, offset_s, delay_s, max_chars=42, max_lines=2, min_s=1.2):
    """Greedy: fill a line to max_chars, a cue to max_lines, and always end a cue
    at sentence-final punctuation so a thought is never split across cards."""
    out, lines, cur, start, prev_end = [], [], "", None, 0.0
    for w in words:
        t = w["text"]
        if start is None:
            start = offset_s + delay_s + w["start"]
        if cur and len(cur) + 1 + len(t) > max_chars:
            lines.append(cur)
            cur = ""
            if len(lines) == max_lines:
                _flush(lines, start, offset_s + delay_s + prev_end, out)
                lines, start = [], offset_s + delay_s + w["start"]
        cur = (cur + " " + t).strip()
        prev_end = w["end"]
        if t.endswith((".", "?", "!")):
            lines.append(cur)
            cur = ""
            _flush(lines, start, offset_s + delay_s + prev_end, out)
            lines, start = [], None
    if cur:
        lines.append(cur)
    if lines:
        _flush(lines, start, offset_s + delay_s + prev_end, out)
    # minimum readable duration, without overlapping the next cue
    for i, c in enumerate(out):
        want = c["start"] + min_s
        nxt = out[i + 1]["start"] if i + 1 < len(out) else float("inf")
        c["end"] = max(c["end"], min(want, nxt))
    return out


def ass_time(s):
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{sec:05.2f}"


def srt_time(s):
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(sec):02d},{int(round((sec - int(sec)) * 1000)):03d}"


# BorderStyle 3: the box is drawn in OutlineColour, padded by Outline px (libass); dark ink at ~70 %.
HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Inter,40,&H00FFFFFF,&H00FFFFFF,&H33080A0D,&H00000000,0,0,0,0,100,100,0,0,3,14,0,2,200,200,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def main():
    audio = json.loads((OUT / "audio" / "index.json").read_text())
    events, srt, timeline = [], [], []
    for row in audio:
        words = attach_punctuation(row["words"], row["text"])
        for c in cues(words, row["startS"], row["leadS"]):
            events.append(f"Dialogue: 0,{ass_time(c['start'])},{ass_time(c['end'])},Cap,,0,0,0,,{c['text']}")
            srt.append((c["start"], c["end"], c["text"].replace("\\N", "\n")))
        timeline.append({"id": row["id"], "startS": row["startS"], "segmentS": row["segmentS"]})
    (OUT / "captions.ass").write_text(HEADER + "\n".join(events) + "\n")
    (OUT / "captions.srt").write_text("".join(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{txt}\n\n" for i, (a, b, txt) in enumerate(srt, 1)))
    (OUT / "timeline.json").write_text(json.dumps(timeline, indent=1))
    total = audio[-1]["startS"] + audio[-1]["segmentS"]
    print(f"{len(srt)} cues, total {total:.1f}s -> captions.ass / captions.srt / timeline.json")


if __name__ == "__main__":
    main()
