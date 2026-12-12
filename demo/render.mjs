// Renders demo/index.html frame by frame, from the narration timeline (out/audio/index.json), one real run
// (take.json) and the scorer's output (../results/scores.json), then muxes the narration and burns the captions.
//   node render.mjs                 -> out/testreach-demo.mp4 (+ .srt, contact.png)
//   node render.mjs --frame 12.5 f.png
import { chromium } from "playwright";
import { spawn, execFileSync } from "node:child_process";
import { readFileSync, mkdirSync, copyFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, "out");
const FPS = 30, LIMIT = 59.5;
const ffmpeg = process.env.FFMPEG || "ffmpeg";
const audio = JSON.parse(readFileSync(path.join(out, "audio", "index.json")));
const data = { take: JSON.parse(readFileSync(path.join(here, "take.json"))), scores: JSON.parse(readFileSync(path.join(here, "..", "results", "scores.json"))), audio };

const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
await page.goto("file://" + path.join(here, "index.html"));
const duration = await page.evaluate(async (d) => { await document.fonts.ready; return window.init(d); }, data);
mkdirSync(out, { recursive: true });

if (process.argv.includes("--frame")) {
  const i = process.argv.indexOf("--frame");
  await page.evaluate((t) => window.seek(t), Number(process.argv[i + 1]));
  await page.screenshot({ path: process.argv[i + 2] });
  await browser.close();
  process.exit(0);
}
if (duration > LIMIT) { console.error(`${duration.toFixed(1)} s is over the limit of ${LIMIT} s`); process.exit(1); }

// 1. silent picture
const silent = path.join(out, "picture.mp4");
const ff = spawn(ffmpeg, ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS), "-i", "-",
  "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", silent], { stdio: ["pipe", "inherit", "inherit"] });
const n = Math.round(duration * FPS);
for (let f = 0; f < n; f++) {
  await page.evaluate((t) => window.seek(t), f / FPS);
  const buf = await page.screenshot({ type: "jpeg", quality: 95 });
  if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
}
ff.stdin.end();
await new Promise((r) => ff.on("close", r));
await browser.close();

// 2. narration: each beat's MP3 placed at its start + lead, mixed into one track
const inputs = audio.flatMap((b) => ["-i", path.join(out, "audio", b.mp3)]);
const delays = audio.map((b, i) => `[${i + 1}:a]aresample=48000,adelay=${Math.round((b.startS + b.leadS) * 1000)}:all=1[a${i}]`).join(";");
const mix = `${delays};${audio.map((_, i) => `[a${i}]`).join("")}amix=inputs=${audio.length}:normalize=0,apad,atrim=duration=${duration.toFixed(3)},loudnorm=I=-16:TP=-1.5:LRA=11[a]`;
const final = path.join(out, "testreach-demo.mp4");
execFileSync(ffmpeg, ["-y", "-loglevel", "error", "-i", silent, ...inputs, "-filter_complex", mix + ";[0:v]ass=captions.ass[v]",
  "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
  "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", final], { cwd: out, stdio: "inherit" });
copyFileSync(path.join(out, "captions.srt"), final.replace(/\.mp4$/, ".srt"));
execFileSync(ffmpeg, ["-y", "-loglevel", "error", "-i", final, "-vf", "fps=1/5,scale=480:-1,tile=4x3", "-frames:v", "1", path.join(out, "contact.png")]);
writeFileSync(path.join(out, "render.json"), JSON.stringify({ frames: n, seconds: duration, take: data.take.id, scoresRuns: Object.fromEntries(Object.entries(data.scores.arms).filter(([, v]) => v.runs).map(([k, v]) => [k, v.runs])) }, null, 1));
console.log(`${final}: ${n} frames, ${duration.toFixed(1)} s`);
