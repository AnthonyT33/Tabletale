"""Build the done chime, app/assets/sounds/done-chime.wav, from plain sine maths.

    uv run python tools/build_chime.py

Needs only the standard library. The output is committed and shipped; rerun this after changing the recipe below.
"""
import io
import math
import struct
import wave
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUTPUT = REPO / "app" / "assets" / "sounds" / "done-chime.wav"

RATE = 48000
SECONDS = 0.9
PEAK = 0.4
NOTES = ((659.25, 0.0), (987.77, 0.18))
PARTIALS = ((1.0, 1.0), (2.0, 0.25), (3.0, 0.08))
DECAY = 5.5
FADE_IN = 0.04
FADE_OUT = 0.04


def _sample(t):
    total = 0.0
    for freq, start in NOTES:
        if t < start:
            continue
        age = t - start
        envelope = math.exp(-DECAY * age) * min(1.0, age / FADE_IN) ** 2
        total += envelope * sum(gain * math.sin(2 * math.pi * freq * mult * age) for mult, gain in PARTIALS)
    return total * min(1.0, (SECONDS - t) / FADE_OUT) ** 2


def chime_bytes():
    """The chime as a mono 48 kHz 16-bit WAV file's bytes; the same on every call."""
    count = round(SECONDS * RATE)
    values = [_sample(i / RATE) for i in range(count)]
    scale = PEAK * 32767 / max(abs(v) for v in values)
    frames = struct.pack(f"<{count}h", *(round(v * scale) for v in values))
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(frames)
    return out.getvalue()


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(chime_bytes())
    print(f"Wrote {OUTPUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
