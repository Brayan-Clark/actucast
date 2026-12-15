"""Changer le dossier des voix sans rien perdre ni garder en double.

Même règle qu'Orbit (electron/storage-locations.js) : on fusionne l'ancien
dossier dans le nouveau. Un fichier déjà présent à l'arrivée, de même nom et
de même taille, est un doublon : l'original est supprimé. Un fichier de même
nom mais différent n'est jamais écrasé : il reste à sa place et il est signalé.
"""
import os
import shutil


def folder_size(path):
    total = files = 0
    for base, _dirs, names in os.walk(path):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(base, name))
                files += 1
            except OSError:
                pass
    return total, files


def check_target(current, target):
    """Erreur (texte) si `target` ne peut pas servir de dossier, sinon None."""
    if not target or not os.path.isabs(target):
        return "Indique un chemin complet (par exemple ~/.local/share/voix-piper)."
    target = os.path.abspath(target)
    if os.path.dirname(target) == target:
        return "La racine du disque ne peut pas servir de dossier."
    current = os.path.abspath(current)
    if target == current:
        return "C'est déjà ce dossier."
    if target.startswith(current + os.sep) or current.startswith(target + os.sep):
        return "Le nouveau dossier ne peut pas être à l'intérieur de l'actuel (ni l'inverse)."
    # Un lien symbolique peut cacher le même dossier : déplacer prendrait
    # chaque voix pour son propre doublon et la supprimerait.
    rt, rc = os.path.realpath(target), os.path.realpath(current)
    if rt == rc:
        return "C'est déjà ce dossier (par un lien symbolique)."
    if rt.startswith(rc + os.sep) or rc.startswith(rt + os.sep):
        return "Le nouveau dossier ne peut pas être à l'intérieur de l'actuel (ni l'inverse)."
    return None


def merge_into(src, dst, report=None, base=None):
    """Fusionne src dans dst. Rend {moved, deduplicated, saved_bytes, conflicts}."""
    report = report or {"moved": 0, "deduplicated": 0, "saved_bytes": 0, "conflicts": []}
    base = base or src
    if not os.path.isdir(src):
        return report
    os.makedirs(dst, exist_ok=True)
    for name in sorted(os.listdir(src)):
        a, b = os.path.join(src, name), os.path.join(dst, name)
        if not os.path.exists(b):
            shutil.move(a, b)
            report["moved"] += 1
        elif os.path.isdir(a) and os.path.isdir(b):
            merge_into(a, b, report, base)
        elif os.path.isfile(a) and os.path.isfile(b) and os.path.getsize(a) == os.path.getsize(b):
            report["saved_bytes"] += os.path.getsize(a)
            os.remove(a)
            report["deduplicated"] += 1
        else:
            report["conflicts"].append(os.path.relpath(a, base))
    try:
        if not os.listdir(src):
            os.rmdir(src)
    except OSError:
        pass
    return report
