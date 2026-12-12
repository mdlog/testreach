# Demo video

Under a minute, rendered from data, not screen-recorded: every number on screen and in the narration comes from
`take.json` (one real run of `python -m testreach.ask`, kept with its API response id and `usage`) or from
`../results/scores.json` (the scorer's output). If the scores are not final (an arm with fewer than three runs, or
no decision), the picture carries a red DRAFT chip.

The function in `take.json` was picked by a rule fixed before the run (`pick.py`: the first of the eligible
functions that are neither registered nor piloted, after a shuffle with seed 20261213), not for its result.

```
python demo/pick.py                                              # the function
SUBQ_API_KEY=... python -m testreach.ask "<function>" demo/take.json   # the take (one full-repository request)
python3 -m venv demo/.venv && demo/.venv/bin/pip install edge-tts==7.4.2
cd demo && npm install && .venv/bin/python tts.py && python3 captions.py && node render.mjs && ./verify.sh
```

Pieces: `script.py` (narration as templates over the data), `tts.py` (edge-tts, voice en-US-AndrewNeural, word
timings; refuses anything over 59 s), `captions.py` (burned-in captions and the SRT), `index.html` (the picture, a
`seek(t)` function whose changes are anchored to the narration's words), `render.mjs` (Playwright screenshots of every
frame at 30 fps, narration mix, captions), `verify.sh`. Output in `out/` (not committed).
