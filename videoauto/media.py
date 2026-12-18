"""Rendu vidéo avec ffmpeg : clips de slides, cartons animés, assemblage final avec transitions."""
import os
import subprocess

from .project import is_video

FPS = 25
TRANSITIONS = ["fade", "fadeblack", "smoothleft", "smoothup", "slideleft", "circleopen", "wipeleft",
               "zoomin", "radial", "dissolve", "hblur", "smoothright", "circleclose"]
X264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "4"]
# clips intermédiaires : encodage rapide et quasi sans perte (ils sont réencodés à l'assemblage)
X264_FAST = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-threads", "4"]


class FFmpegError(RuntimeError):
    pass


def ffmpeg(*args, cwd=None):
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], cwd=cwd,
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise FFmpegError(f"ffmpeg a échoué : {r.stderr.strip()[-800:]}")


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def media_input(path):
    # Les médias importés doivent être autonomes, sans playlist ni ressource distante.
    return ["-protocol_whitelist","file","-format_whitelist",
            "image2,image2pipe,png_pipe,jpeg_pipe,bmp_pipe,webp_pipe,gif,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi",
            *_media_args(path)]


def _media_args(path):
    if path.lower().endswith(".gif"):
        return ["-ignore_loop", "0", "-i", path]
    if is_video(path):
        return ["-stream_loop", "-1", "-i", path]
    return ["-loop", "1", "-framerate", str(FPS), "-i", path]


def kenburns(W, H, n_frames, rnd, direction=None):
    """Zoom lent (avant ou arrière) avec léger déplacement aléatoire."""
    z = 0.08
    zoom_in = direction == "in" if direction in ("in","out") else rnd.random() < 0.5
    zoom = f"1+{z}*on/{n_frames}" if zoom_in else f"{1 + z}-{z}*on/{n_frames}"
    dx = rnd.choice(["0", "0.5", "-0.5"])
    x = f"iw/2-(iw/zoom/2)+({dx})*(iw-iw/zoom)/2*on/{n_frames}"
    return f"scale={W * 2}:{H * 2},zoompan=z='{zoom}':x='{x}':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS}"


def render_slide(media, out, W, H, n_frames, ass_file, ken_burns, rnd, cwd):
    """Image ou vidéo, centrée sur un fond flou d'elle-même, + zoom lent + textes."""
    if isinstance(media, list):
        # Les légendes sont appliquées après la concaténation pour garder le temps de la narration.
        sources = media[:min(n_frames,6)]
        inputs, filters = [], []
        for i, source in enumerate(sources):
            n = (i+1)*n_frames//len(sources) - i*n_frames//len(sources)
            inputs.extend(media_input(source))
            filters.append(f"[{i}:v]fps={FPS},trim=end_frame={n},setpts=PTS-STARTPTS,"
                           f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
                           f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x142033,setsar=1,format=yuv420p[p{i}]")
        clips = "".join(f"[p{i}]" for i in range(len(sources)))
        filters.append(f"{clips}concat=n={len(sources)}:v=1:a=0,ass={os.path.basename(ass_file)}[v]")
        ffmpeg(*inputs, "-filter_complex_threads","2","-filter_complex",";".join(filters),"-map","[v]",
               "-frames:v",str(n_frames),"-r",str(FPS),*X264_FAST,"-an",out,cwd=cwd)
        return
    blur = max(10, round(30 * min(W, H) / 720))
    fc = (f"[0:v]fps={FPS},setsar=1,split=2[a][b];"
          f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma={blur},"
          f"eq=brightness=-0.12[bg];"
          f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1,setsar=1")
    if ken_burns and not is_video(media):
        fc += "," + kenburns(W, H, n_frames, rnd, ken_burns)
    if ass_file:
        fc += f",ass={os.path.basename(ass_file)}"
    fc += ",format=yuv420p[v]"
    ffmpeg(*media_input(media), "-filter_complex", fc, "-map", "[v]", "-frames:v", str(n_frames),
           "-r", str(FPS), *X264_FAST, "-an", out, cwd=cwd)


def render_card(bg, txt, out, W, H, n_frames, text_in, fade_in=0.0, fade_out=0.0):
    dur = n_frames / FPS
    fc = (f"[1:v]format=rgba,fade=t=in:st={text_in}:d=0.25:alpha=1[t];"
          f"[0:v][t]overlay=0:0,scale={W * 2}:{H * 2},"
          f"zoompan=z='1+0.06*on/{n_frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS}")
    if fade_in:
        fc += f",fade=t=in:st=0:d={fade_in}"
    if fade_out:
        fc += f",fade=t=out:st={dur - fade_out:.3f}:d={fade_out}"
    fc += ",format=yuv420p[v]"
    ffmpeg("-loop", "1", "-framerate", str(FPS), "-i", bg, "-loop", "1", "-framerate", str(FPS), "-i", txt,
           "-filter_complex", fc, "-map", "[v]", "-frames:v", str(n_frames), "-r", str(FPS), *X264_FAST, "-an", out)


def assemble(parts, out, W, H, audio, total, *, transitions, trans_frames, logo=None, progress_color=None):
    """parts = [(fichier, frames_de_contenu)] ; chaque clip sauf le dernier a trans_frames images en plus.

    Le clip k+1 démarre (visuellement et à l'oreille) exactement après le contenu du clip k :
    le fondu se fait pendant les trans_frames images supplémentaires.
    """
    inputs, fc = [], []
    for i, (path, _) in enumerate(parts):
        inputs += ["-i", path]
        fc.append(f"[{i}:v]settb=AVTB,fps={FPS},format=yuv420p,setsar=1[v{i}]")
    if trans_frames and len(parts) > 1:
        d = trans_frames / FPS
        last, start = "v0", 0
        for k in range(1, len(parts)):
            start += parts[k - 1][1]
            fc.append(f"[{last}][v{k}]xfade=transition={transitions[k - 1]}:duration={d:.3f}:"
                      f"offset={start / FPS:.3f}[x{k}]")
            last = f"x{k}"
    else:
        fc.append("".join(f"[v{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[cat]")
        last = "cat"
    n = len(parts)
    if logo:
        inputs += ["-i", logo]
        lw, m = round(W * (0.16 if H > W else 0.11)), round(min(W, H) * 0.035)
        fc.append(f"[{n}:v]scale={lw}:-1,format=rgba,colorchannelmixer=aa=0.9[lg];"
                  f"[{last}][lg]overlay=W-w-{m}:{m}[wl]")
        last, n = "wl", n + 1
    if progress_color:
        h = max(4, round(min(W, H) * 0.008))
        fc.append(f"color=c=0x{progress_color.lstrip('#')}:s={W}x{h}:r={FPS}[pb];"
                  f"[{last}][pb]overlay=x='-w+w*t/{total:.3f}':y=H-h:shortest=1[pg]")
        last = "pg"
    fc.append(f"[{last}]format=yuv420p[vout]")
    inputs += ["-i", audio]
    ffmpeg(*inputs, "-filter_complex", ";".join(fc), "-map", "[vout]", "-map", f"{n}:a", *X264,
           "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart", out)
