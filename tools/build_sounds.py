"""Generate the built-in starter sounds (static/sounds/*.wav) from scratch.

    python tools/build_sounds.py

Plain synthesis with the standard library only, so the files are ours to ship (no
licence to worry about). Short, mono, 22 kHz: ~40-110 KB each.
"""
from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

RATE = 22050
OUT = Path(__file__).resolve().parent.parent / "static" / "sounds"


def buf(sec: float) -> list[float]:
    return [0.0] * int(sec * RATE)


def add(dst: list[float], src: list[float], at: float, gain: float = 1.0) -> None:
    o = int(at * RATE)
    for i, v in enumerate(src):
        if o + i < len(dst):
            dst[o + i] += v * gain


def env(i: int, n: int, attack: float = 0.004, decay: float | None = None, release: float = 0.03) -> float:
    t = i / RATE
    a = min(1.0, t / attack) if attack else 1.0
    d = math.exp(-t / decay) if decay else 1.0
    r = min(1.0, (n - i) / (release * RATE)) if release else 1.0
    return a * d * r


def bell(freq: float, sec: float, decay: float = 0.5) -> list[float]:
    """Inharmonic partials, the higher ones dying faster."""
    parts = [(1.0, 1.0, 1.0), (2.0, 0.6, 0.7), (2.76, 0.4, 0.5), (5.4, 0.25, 0.3), (8.93, 0.12, 0.2)]
    n = int(sec * RATE)
    return [sum(a * math.sin(2 * math.pi * freq * m * i / RATE) * math.exp(-i / RATE / (decay * k))
                for m, a, k in parts) * env(i, n) for i in range(n)]


def brass(freq: float, sec: float, bright: int = 6, decay: float | None = None) -> list[float]:
    n = int(sec * RATE)
    out = []
    for i in range(n):
        t = i / RATE
        vib = 1 + 0.004 * math.sin(2 * math.pi * 5.5 * t) * min(1, t / 0.15)
        s = sum(math.sin(2 * math.pi * freq * k * vib * t) / k for k in range(1, bright + 1))
        out.append(s * env(i, n, attack=0.025, decay=decay, release=0.08))
    return out


def tone(freq: float, sec: float, shape: str = "sine", decay: float | None = None) -> list[float]:
    n = int(sec * RATE)
    out = []
    for i in range(n):
        ph = (freq * i / RATE) % 1.0
        v = math.sin(2 * math.pi * ph) if shape == "sine" else (
            0.6 if ph < 0.5 else -0.6) if shape == "square" else 4 * abs(ph - 0.5) - 1
        out.append(v * env(i, n, decay=decay, release=0.015))
    return out


def sweep(f0: float, f1: float, sec: float) -> list[float]:
    n, ph, out = int(sec * RATE), 0.0, []
    for i in range(n):
        f = f0 * (f1 / f0) ** (i / n)
        ph += f / RATE
        out.append((math.sin(2 * math.pi * ph) + 0.3 * math.sin(4 * math.pi * ph)) * env(i, n, release=0.05))
    return out


def save(name: str, s: list[float]) -> None:
    peak = max(abs(x) for x in s) or 1.0
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(32767 * 0.85 * x / peak)) for x in s))
    print(f"  {name}.wav  {len(s) / RATE:.1f} s")


def main() -> None:
    random.seed(7)
    s = buf(1.4); add(s, bell(1318.5, 1.2, 0.35), 0); add(s, bell(1975.5, 1.2, 0.35), 0.13); save("chime", s)

    s = buf(1.9)
    for at, f, d in [(0, 523.3, 0.16), (0.15, 659.3, 0.16), (0.30, 784.0, 0.16)]:
        add(s, brass(f, d), at, 0.8)
    add(s, brass(1046.5, 1.4, decay=0.9), 0.45); add(s, brass(523.3, 1.4, decay=0.9), 0.45, 0.5)
    save("fanfare", s)

    s = buf(1.6); add(s, sweep(350, 1500, 0.4), 0, 0.6)
    add(s, bell(2093.0, 1.1, 0.3), 0.42); add(s, bell(2637.0, 1.0, 0.3), 0.55, 0.8); save("record", s)

    s = buf(0.9)
    for k, f in enumerate([784.0, 987.8, 1174.7]):
        add(s, tone(f, 0.09, "square"), k * 0.08, 0.5)
    add(s, tone(1568.0, 0.55, "square", decay=0.2), 0.24, 0.5); save("levelup", s)

    n = int(0.6 * RATE); ph = 0.0; s = []
    for i in range(n):
        f = 45 + 80 * math.exp(-i / RATE / 0.05)
        ph += f / RATE
        noise = (random.random() * 2 - 1) * math.exp(-i / RATE / 0.02) * 0.5
        s.append((math.sin(2 * math.pi * ph) + noise) * env(i, n, attack=0.002, decay=0.18))
    save("thud", s)

    s = buf(2.4); add(s, bell(196.0, 2.4, 0.9), 0); add(s, bell(392.0, 2.0, 0.4), 0, 0.3); save("toll", s)

    s = buf(2.2)
    add(s, brass(196.0, 0.45, bright=4), 0, 0.8); add(s, brass(185.0, 0.45, bright=4), 0.45, 0.8)
    add(s, brass(98.0, 1.3, bright=5, decay=0.7), 0.9); add(s, brass(92.5, 1.3, bright=3, decay=0.7), 0.9, 0.6)
    save("doom", s)

    n = int(2.8 * RATE)
    parts = [(1.0, 1.0, 1.6), (1.48, 0.6, 1.2), (2.11, 0.5, 0.9), (2.83, 0.35, 0.7), (3.9, 0.25, 0.5), (5.2, 0.15, 0.3)]
    s = [sum(a * math.sin(2 * math.pi * 98 * m * (1 + 0.002 * math.sin(i / RATE * 3)) * i / RATE)
             * math.exp(-i / RATE / k) for m, a, k in parts)
         * min(1.0, i / (0.01 * RATE)) * min(1.0, (n - i) / (0.1 * RATE)) for i in range(n)]
    save("gong", s)

    s = buf(2.1)
    for k in range(3):
        add(s, tone(880, 0.13, "triangle"), k * 0.5, 0.7)
    add(s, tone(1760, 0.6, "triangle", decay=0.35), 1.5); save("start", s)

    save("blip", tone(1200, 0.09, "sine"))


if __name__ == "__main__":
    main()
