"""Générateur de bande-son procédurale (libre de droits, différente à chaque vidéo).

- Fond musical lo-fi/tech : pads d'accords, basse, arpège, batterie légère
- Intro : montée (riser) + impact
- Whoosh discret à chaque changement de slide
"""
import random
import wave

import numpy as np

SR = 44100

PROGRESSIONS = [  # degrés dans la gamme majeure (0 = I)
    [0, 4, 5, 3],   # I  V  vi IV
    [5, 3, 0, 4],   # vi IV I  V
    [1, 4, 0, 5],   # ii V  I  vi
    [0, 5, 3, 4],   # I  vi IV V
    [3, 4, 2, 5],   # IV V  iii vi
]
MAJOR = [0, 2, 4, 5, 7, 9, 11]


def write_wav(path, stereo):
    pcm = (np.clip(stereo, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def env_adsr(n, attack, release):
    e = np.ones(n)
    a, r = min(int(attack * SR), n), min(int(release * SR), n)
    if a:
        e[:a] = np.linspace(0, 1, a)
    if r:
        e[n - r:] *= np.linspace(1, 0, r)
    return e


def add(track, sig, start, pan=0.0):
    """Ajoute un signal mono dans la piste stéréo à l'échantillon start (pan -1..1)."""
    if start >= len(track):
        return
    sig = sig[: len(track) - start]
    track[start:start + len(sig), 0] += sig * np.sqrt((1 - pan) / 2)
    track[start:start + len(sig), 1] += sig * np.sqrt((1 + pan) / 2)


def echo(track, delay_s, feedback=0.35, taps=4):
    out = track.copy()
    d = int(delay_s * SR)
    for k in range(1, taps + 1):
        shifted = np.zeros_like(track)
        shifted[d * k:] = track[: len(track) - d * k]
        if k % 2:  # ping-pong
            shifted = shifted[:, ::-1]
        out += shifted * feedback ** k
    return out


# ---------- instruments ----------

def pad(freqs, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    left, right = np.zeros(n), np.zeros(n)
    for f in freqs:
        for det, side in ((0.997, left), (1.003, right), (1.0, None)):
            s = np.sin(2 * np.pi * f * det * t) + 0.25 * np.sin(4 * np.pi * f * det * t)
            if side is None:
                left += s * 0.5
                right += s * 0.5
            else:
                side += s
    e = env_adsr(n, 0.4, 0.6)
    return np.stack([left * e, right * e], axis=1) / (len(freqs) * 3)


def pluck(f, dur=0.35):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(4 * np.pi * f * t) + 0.15 * np.sin(6 * np.pi * f * t))
    return s * np.exp(-t * 9) * env_adsr(n, 0.003, 0.02)


def bass(f, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = np.sin(2 * np.pi * f * t) + 0.2 * np.sin(4 * np.pi * f * t)
    return s * np.exp(-t * 2.5) * env_adsr(n, 0.01, 0.05)


def kick(dur=0.4):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 45 + 90 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)


def snare(rng, dur=0.2):
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = np.diff(rng.standard_normal(n + 1))
    return 0.35 * noise * np.exp(-t * 22) + 0.4 * np.sin(2 * np.pi * 190 * t) * np.exp(-t * 35)


def hat(rng, dur=0.06):
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = np.diff(np.diff(rng.standard_normal(n + 2)))
    return 0.12 * noise * np.exp(-t * 70)


def whoosh(rng, dur=0.6):
    n = int(dur * SR)
    t = np.linspace(0, 1, n)
    noise = np.diff(rng.standard_normal(n + 1))
    bell = np.sin(np.pi * t) ** 3
    return 0.18 * noise * bell


def riser_impact(rng, rise=1.4):
    """Montée de bruit + sweep, puis gros impact grave. Renvoie (signal stéréo, temps de l'impact)."""
    n_rise = int(rise * SR)
    t = np.linspace(0, 1, n_rise)
    noise = np.diff(rng.standard_normal(n_rise + 1)) * (t ** 2.5) * 0.25
    sweep_f = 200 + 1400 * t ** 2
    sweep = np.sin(2 * np.pi * np.cumsum(sweep_f) / SR) * (t ** 2) * 0.12
    rise_sig = noise + sweep

    n_imp = int(2.5 * SR)
    ti = np.arange(n_imp) / SR
    f = 30 + 80 * np.exp(-ti * 12)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-ti * 2.2) * 0.9
    crash = np.diff(rng.standard_normal(n_imp + 1)) * np.exp(-ti * 5) * 0.15

    out = np.zeros((n_rise + n_imp, 2))
    add(out, rise_sig, 0, pan=0)
    add(out, boom, n_rise)
    add(out, crash, n_rise, pan=-0.3)
    add(out, crash * 0.8, n_rise + 200, pan=0.3)
    return out, rise


# ---------- composition ----------

def compose_loop(rng, rnd, bpm, root, progression, bars_per_chord=2):
    beat = 60.0 / bpm
    bar = 4 * beat
    n_bars = len(progression) * bars_per_chord
    n = int(n_bars * bar * SR)
    pads = np.zeros((n, 2))
    drums = np.zeros((n, 2))
    arp = np.zeros((n, 2))
    k, sn = kick(), snare(rng)
    arp_pattern = [rnd.choice([0, 1, 2, 3, 2, 1]) for _ in range(8)]
    swing = 0.03 * beat

    for ci, deg in enumerate(progression):
        notes = [root + 12 + MAJOR[(deg + i) % 7] + 12 * ((deg + i) // 7) for i in (0, 2, 4, 6)]
        start_bar = ci * bars_per_chord
        start = int(start_bar * bar * SR)
        dur = bars_per_chord * bar
        pads[start:start + int(dur * SR)] += pad([hz(m) for m in notes], dur)[: n - start]
        for b in range(bars_per_chord):
            bar_start = (start_bar + b) * bar
            # basse sur les temps 1 et 3 (+ petite note sur le 4 "et")
            for pos, length in ((0, 2 * beat), (2 * beat, 1.5 * beat), (3.5 * beat, 0.5 * beat)):
                add(pads, bass(hz(notes[0] - 24), length) * 0.5, int((bar_start + pos) * SR))
            for q in range(4):
                tq = bar_start + q * beat
                if q in (0, 2):
                    add(drums, k * 0.8, int(tq * SR))
                if q in (1, 3):
                    add(drums, sn * 0.5, int(tq * SR))
                for e in (0, 1):  # hi-hats en croches, légèrement swing
                    add(drums, hat(rng), int((tq + e * beat / 2 + (swing if e else 0)) * SR), pan=0.4)
            for s in range(8):  # arpège en croches
                m = notes[arp_pattern[s] % len(notes)] + 12
                add(arp, pluck(hz(m)) * 0.25, int((bar_start + s * beat / 2) * SR), pan=-0.3 if s % 2 else 0.3)

    arp = echo(arp, 0.75 * beat, 0.3, 3)
    return pads, drums, arp


def tile(loop, n):
    reps = int(np.ceil(n / len(loop)))
    return np.tile(loop, (reps, 1))[:n]


def ramp(n, points):
    """Enveloppe de gain à partir de [(seconde, gain), ...]."""
    xs = [p[0] * SR for p in points]
    ys = [p[1] for p in points]
    return np.interp(np.arange(n), xs, ys)[:, None]


def make_soundtrack(path, total, intro_dur=0.0, outro_dur=0.0, transitions=(), seed=None, whooshes=True, with_music=True):
    """Écrit la bande-son complète (musique + sfx) de durée total secondes. Renvoie une description."""
    rnd = random.Random(seed)
    rng = np.random.default_rng(rnd.randrange(2 ** 32))
    bpm = rnd.randint(84, 100)
    root = rnd.choice([45, 46, 47, 48, 50, 52, 53])  # La2..Fa3
    progression = rnd.choice(PROGRESSIONS)
    n = int(total * SR)

    pads, drums, arp = compose_loop(rng, rnd, bpm, root, progression)
    pads, drums, arp = tile(pads, n), tile(drums, n), tile(arp, n)

    # Pendant l'intro : pads seuls ; ensuite tout ; outro : on enlève la batterie
    start_full = intro_dur
    end_full = max(start_full + 1, total - outro_dur)
    drums_gain = ramp(n, [(0, 0), (start_full, 0), (start_full + 0.05, 1), (end_full, 1), (end_full + 1.5, 0), (total, 0)])
    arp_gain = ramp(n, [(0, 0.3), (start_full, 0.3), (start_full + 2, 1), (end_full, 1), (total, 0.6)])
    mix = pads * 0.9 + drums * drums_gain * 0.8 + arp * arp_gain
    if not with_music:  # seulement les effets (musique fournie par l'utilisateur)
        mix *= 0

    # Fondu d'entrée/sortie global
    mix *= ramp(n, [(0, 0), (0.8, 1), (max(0.9, total - 2.5), 1), (total, 0)])

    if intro_dur > 0:
        sfx, impact_t = riser_impact(rng, rise=min(1.4, intro_dur * 0.4))
        sfx_track = np.zeros((n, 2))
        sfx_track[: len(sfx)] += sfx[: n]
        mix += sfx_track * 0.8

    if whooshes:
        for t in transitions:
            w = whoosh(rng)
            add(mix, w, max(0, int((t - 0.3) * SR)), pan=rnd.uniform(-0.5, 0.5))

    peak = np.max(np.abs(mix)) or 1.0
    write_wav(path, mix / peak * 0.85)
    if not with_music:
        return "effets seuls"
    names = ["La", "Si♭", "Si", "Do", "Ré", "Mi", "Fa"]
    key = names[[45, 46, 47, 48, 50, 52, 53].index(root)]
    return f"{bpm} BPM, tonalité {key} majeur, progression {progression}"


if __name__ == "__main__":
    print(make_soundtrack("test_music.wav", 30, intro_dur=4, outro_dur=3, transitions=[10, 18]))
