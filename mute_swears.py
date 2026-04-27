import whisper
import re
import subprocess
from pathlib import Path
import torch

# ================= НАСТРОЙКИ =================

VIDEO_PATH = Path(r"D:\montaj\perebor.mp4")
SWEARLIST_PATH = Path(r"C:\Users\denis\Desktop\swearlist.txt")

OUTPUT_PATH = VIDEO_PATH.with_name(VIDEO_PATH.stem + "_muted.mp4")
FILTER_FILE = OUTPUT_PATH.with_suffix(".filters.txt")

SHORT_WORD_THRESHOLD = 0.35
SHORT_WORD_AUDIBLE   = 0.45
LONG_WORD_AUDIBLE    = 0.30

FADE = 0.04
TAIL = 0.18

VOLUME_FADE = 0.40
VOLUME_MUTE = 0.00   # безопасно для YouTube

# =============================================

device = "cuda" if torch.cuda.is_available() else "cpu"
print("Device:", device)

print("Loading Whisper...")
model = whisper.load_model("small", device=device)

print("Transcribing video...")
result = model.transcribe(
    str(VIDEO_PATH),
    language="ru",
    word_timestamps=True
)

# ===== ЗАГРУЗКА МАТОВ =====

with open(SWEARLIST_PATH, "r", encoding="utf-8") as f:
    raw = f.read().lower().replace("ё", "е")

strong_part, soft_part = raw.split("|")

STRONG_ROOTS = [w.strip() for w in strong_part.split(",") if w.strip()]
SOFT_ROOTS   = [w.strip() for w in soft_part.split(",") if w.strip()]

strong_re = re.compile(
    "(" + "|".join(re.escape(w) for w in STRONG_ROOTS) + ")",
    re.IGNORECASE
)

soft_re = re.compile(
    "^(" + "|".join(re.escape(w) for w in SOFT_ROOTS) + ")[а-я]*$",
    re.IGNORECASE
)

segments = []

# ===== ПОИСК МАТОВ =====

for seg in result["segments"]:
    for w in seg.get("words", []):

        word = re.sub(r"[^а-я]", "", w["word"].lower().replace("ё", "е"))
        if not word:
            continue

        if not (strong_re.search(word) or soft_re.match(word)):
            continue

        ws, we = w["start"], w["end"]
        dur = we - ws

        audible = dur * (
            SHORT_WORD_AUDIBLE if dur <= SHORT_WORD_THRESHOLD
            else LONG_WORD_AUDIBLE
        )

        segments.append((ws + audible, we + TAIL))

# ===== ОБЪЕДИНЕНИЕ =====

segments.sort()
merged = []

for s, e in segments:
    if not merged or s > merged[-1][1]:
        merged.append([s, e])
    else:
        merged[-1][1] = max(merged[-1][1], e)

# ===== FFMPEG =====

if not merged:
    print("No segments to mute found.")
else:
    filters = []

    for s, e in merged:
        filters.extend([
            f"volume=enable='between(t,{max(0,s-FADE)},{s})':volume={VOLUME_FADE}",
            f"volume=enable='between(t,{s},{e})':volume={VOLUME_MUTE}",
            f"volume=enable='between(t,{e},{e+FADE})':volume={VOLUME_FADE}",
        ])

    with open(FILTER_FILE, "w", encoding="utf-8") as f:
        f.write(",".join(filters))

    subprocess.run([
        "ffmpeg",
        "-y",
        "-i", str(VIDEO_PATH),
        "-filter_complex_script", str(FILTER_FILE),
        "-c:v", "copy",
        str(OUTPUT_PATH)
    ], check=True)

    FILTER_FILE.unlink(missing_ok=True)
    print("Done:", OUTPUT_PATH)