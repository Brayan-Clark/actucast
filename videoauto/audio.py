"""Mixage final : voix + musique (baisse auto sous la voix) + normalisation -14 LUFS (standard YouTube/TikTok)."""
import json
import re
import subprocess
import wave

import numpy as np

from .media import FFmpegError, ffmpeg
from .tts import SR


def write_wav(path, audio):
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR), w.writeframes(pcm.tobytes())


def normalize_voice(vt):
    """Même volume de voix quel que soit le moteur (≈ -19 dBFS RMS), pics adoucis."""
    active = vt[np.abs(vt) > 0.01]
    if not len(active):
        return vt
    vt = vt * (0.11 / np.sqrt(np.mean(active ** 2)))
    a = np.abs(vt)
    return np.where(a > 0.9, np.sign(vt) * (0.9 + 0.09 * np.tanh((a - 0.9) / 0.09)), vt).astype(np.float32)


def loudnorm_two_pass(src, dst, target=-14.0):
    """Normalisation EBU R128 en 2 passes (mesure puis correction linéaire, sans « pompage »)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", src, "-af",
                        f"loudnorm=I={target}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    if not m:
        ffmpeg("-i", src, "-af", f"loudnorm=I={target}:TP=-1.5:LRA=11,aresample=44100", dst)
        return
    s = json.loads(m.group())
    if float(s["input_i"]) < -70:  # silence complet
        ffmpeg("-i", src, "-c:a", "pcm_s16le", dst)
        return
    ffmpeg("-i", src, "-af",
           f"loudnorm=I={target}:TP=-1.5:LRA=11:measured_I={s['input_i']}:measured_TP={s['input_tp']}:"
           f"measured_LRA={s['input_lra']}:measured_thresh={s['input_thresh']}:offset={s['target_offset']}:"
           f"linear=true,aresample=44100", "-c:a", "pcm_s16le", dst)


def mix(out, total, soundtrack, *, voice=None, user_track=None, volume=0.35, intro_end=0.0,
        outro_start=None, loudness=-14.0, tmp_mix=None):
    """Produit le WAV final. Sans voix (mode lecture), la musique est le son principal."""
    outro_start = total if outro_start is None else outro_start
    inputs = ["-i", soundtrack]
    music_vol = volume if voice else min(1.0, volume * 2.5)
    boost = f"volume='if(lt(t,{intro_end:.3f})+gt(t,{outro_start:.3f}),2.2,1)':eval=frame" if voice else "anull"
    chain = f"[0:a]volume={music_vol},{boost}[m]"
    idx = 1
    if user_track:
        inputs += ["-protocol_whitelist","file","-format_whitelist","mp3,wav,ogg,flac,mov,mp4,m4a,3gp,3g2,mj2",
                   "-stream_loop", "-1", "-i", user_track]
        chain = (f"[1:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{total:.3f},"
                 f"afade=t=in:d=1.5,afade=t=out:st={max(0, total - 3):.3f}:d=3,volume=0.6[ut];"
                 f"[0:a][ut]amix=inputs=2:duration=first:normalize=0,volume={music_vol},{boost}[m]")
        idx = 2
    if voice:
        inputs += ["-i", voice]
        fc = (f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,asplit=2[v1][v2];{chain};"
              f"[m][v1]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400[md];"
              f"[v2][md]amix=inputs=2:duration=longest:normalize=0[a]")
    else:
        fc = f"{chain};[m]anull[a]"
    raw = tmp_mix or out + ".raw.wav"
    ffmpeg(*inputs, "-filter_complex", fc, "-map", "[a]", "-t", f"{total:.3f}", "-ar", "44100", "-ac", "2",
           "-c:a", "pcm_s16le", raw)
    if loudness:
        loudnorm_two_pass(raw, out, loudness)
    else:
        ffmpeg("-i", raw, "-c:a", "pcm_s16le", out)


__all__ = ["write_wav", "normalize_voice", "mix", "FFmpegError"]
