"""Narrate recorded clips with Kokoro, offline.

    narrate.py TAKE_DIR NARRATION_JSON OUT.mp4 CLIP [CLIP...]

Joins the clips (TAKE_DIR/<clip>.mp4, in order) and lays one spoken line per
entry of NARRATION_JSON over them. Each line is anchored to a scene: the n-th
caption of its clip (scene 1 is the first caption; scene 0 is the clip's start)
plus `at` seconds. Scene times come from the take's events.log, mapped through
the clip's fast-forward segments, so a new take needs no hand-copied timings.
A line that would overlap the previous one starts 0.5 s after it ends; the
report shows how late each line is, which means it is too long for its scene.

Run with the Kokoro virtualenv:
    ~/.cache/fullsend-demo-video/tts/.venv/bin/python narrate.py ...
"""
import json
import os
import subprocess
import sys
from datetime import datetime

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

CACHE = os.path.expanduser("~/.cache/fullsend-demo-video")
FFMPEG = os.environ.get("FFMPEG", f"{CACHE}/tools/ffmpeg/bin/ffmpeg")
FFPROBE = os.path.join(os.path.dirname(FFMPEG), "ffprobe")
TTS = os.environ.get("KOKORO_DIR", f"{CACHE}/tts")
SR, GAP = 24000, 0.5


def duration(path):
    return float(subprocess.check_output([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]))


def scene_times(take, clip):
    """Video-time seconds (within the clip) of the clip's start and each caption."""
    events, current = [], None
    for line in open(os.path.join(take, "events.log")):
        stamp, _, rest = line.rstrip("\n").partition(" ")
        if rest.startswith("clip start "):
            current = rest.split()[2]
            if current == clip:
                events = []          # a later take of the same clip replaces an earlier one
        elif rest.startswith("clip done "):
            current = None
        elif current == clip and rest.startswith("caption "):
            events.append(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
    seg = json.load(open(os.path.join(take, clip, "segments.json")))
    segments = seg["segments"] if isinstance(seg, dict) else seg
    first = float(open(os.path.join(take, clip, "frames.txt")).readline().split()[0])

    def vt(t):
        v = 0.0
        for i, (s, x) in enumerate(segments):
            e = segments[i + 1][0] if i + 1 < len(segments) else float("inf")
            if t <= s:
                break
            v += (min(t, e) - s) / x
        return v
    return [0.0] + [max(0.0, vt(t) - vt(first)) for t in events]


def speak(kokoro, text, spec):
    """Speak one line, applying the spec's pronunciations: {"word": "phonemes"}.

    The line is phonemized as usual, then each word's default phonemes are
    swapped for the chosen ones (e.g. K3s: "kay three z" -> "kay threess").
    """
    lang = spec.get("lang", "en-gb")
    voice, speed = spec.get("voice", "bm_lewis"), spec.get("speed", 1.05)
    fixes = {w: p for w, p in (spec.get("pronunciations") or {}).items() if w in text}
    if not fixes:
        return kokoro.create(text, voice=voice, speed=speed, lang=lang)
    phonemes = kokoro.tokenizer.phonemize(text, lang)
    for word, wanted in fixes.items():
        default = kokoro.tokenizer.phonemize(word, lang).strip()
        if default not in phonemes:
            sys.exit(f"cannot place the pronunciation of {word!r} in: {text}")
        phonemes = phonemes.replace(default, wanted)
    return kokoro.create(phonemes, voice=voice, speed=speed, lang=lang, is_phonemes=True)


def main():
    take, spec_path, out, *clips = sys.argv[1:]
    spec = json.load(open(spec_path))
    offsets, total = {}, 0.0
    for c in clips:
        offsets[c] = total
        total += duration(os.path.join(take, f"{c}.mp4"))
    scenes = {c: scene_times(take, c) for c in clips}

    kokoro = Kokoro(os.path.join(TTS, "kokoro-v1.0.onnx"), os.path.join(TTS, "voices-v1.0.bin"))
    placed, t_free, report = [], 0.0, []
    for line in spec["lines"]:
        if line["clip"] not in offsets:
            continue
        times = scenes[line["clip"]]
        if line["scene"] >= len(times):
            sys.exit(f"{line['clip']} has no scene {line['scene']} (it has {len(times) - 1} captions)")
        want = offsets[line["clip"]] + times[line["scene"]] + line.get("at", 0.5)
        audio, sr = speak(kokoro, line["text"], spec)
        assert sr == SR
        start = max(want, t_free)
        placed.append((start, audio))
        t_free = start + len(audio) / SR + GAP
        report.append((start, len(audio) / SR, start - want, line["text"]))

    end = max(total, t_free + 0.5)
    track = np.zeros(int(end * SR) + SR, dtype=np.float32)
    for start, audio in placed:
        i = int(start * SR)
        track[i:i + len(audio)] += audio
    wav = out + ".wav"
    sf.write(wav, track, SR)
    for start, dur, late, text in report:
        print(f"{start:7.2f} +{dur:5.2f}  late {late:5.2f}  {text[:72]}")
    hold = end - total
    print(f"video {total:.1f}s, narration ends {t_free - GAP:.1f}s, last frame held {max(0.0, hold):.1f}s")

    listing = out + ".clips.txt"
    with open(listing, "w") as f:
        for c in clips:
            f.write(f"file '{os.path.abspath(os.path.join(take, c + '.mp4'))}'\n")
    video = ["-c:v", "copy"] if hold <= 0.05 else ["-vf", f"tpad=stop_mode=clone:stop_duration={hold:.2f}", "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p"]
    subprocess.check_call([FFMPEG, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-i", wav, *video,
                           "-af", "loudnorm=I=-16:TP=-1.5", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out])
    print("wrote", out)


if __name__ == "__main__":
    main()
