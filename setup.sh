#!/usr/bin/env bash
# Installation complète, tout reste dans le dossier du projet :
#   .venv/        Python du projet + Piper
#   .venv-melo/   MeloTTS (Python 3.10 dans .python/, dépendances séparées)
#   .cache/       modèles téléchargés (HuggingFace, NLTK)
# Seul ffmpeg est un outil système.
#   ./setup.sh              installe les moteurs, puis choisis les voix dans Réglages
#   ./setup.sh --with-piper  ajoute les modèles FR/EN historiques
#   ./setup.sh --no-melo    sans MeloTTS (plus léger : ~2 Go en moins)
#   ./setup.sh --hyperframes  installe seulement le rendu HyperFrames (Node.js 22.19+ requis)
set -e
cd "$(dirname "$0")"
ROOT="$PWD"
command -v ffmpeg >/dev/null || { echo "❌ ffmpeg manquant : sudo apt install ffmpeg"; exit 1; }

echo "📦 Environnement principal (.venv)"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt uv
mkdir -p voices images output music

# Dossier des voix : voices/ du projet, ou celui choisi dans Réglages → Voix
# (local.json), par exemple un dossier partagé avec d'autres programmes.
VOICES_DIR="$(.venv/bin/python -c 'from videoauto.paths import voices_dir; print(voices_dir())')"
mkdir -p "$VOICES_DIR"
echo "🗣  Choisis tes voix dans Réglages → Voix ($VOICES_DIR)"
if [[ " $* " == *" --with-piper "* ]]; then
  for VOICE in fr_FR-siwis-medium fr_FR-tom-medium fr_FR-upmc-medium fr_FR-mls-medium en_US-lessac-medium en_US-ryan-medium; do
    [ -f "$VOICES_DIR/$VOICE.onnx" ] || (cd "$VOICES_DIR" && "$ROOT/.venv/bin/python" -m piper.download_voices "$VOICE")
  done
fi

install_hyperframes() {
  echo "🎞  HyperFrames (rendu motion design, dossier .hyperframes/)"
  if ! command -v node >/dev/null || ! node -e 'const [a,b]=process.versions.node.split(".").map(Number);process.exit(a>22||(a==22&&b>=19)?0:1)'; then
    echo "   ⚠️  Node.js 22.19+ introuvable : HyperFrames ignoré (le rendu ffmpeg reste disponible)"; return
  fi
  (cd .hyperframes && npm install --no-fund --no-audit --silent) && \
  HYPERFRAMES_NO_TELEMETRY=1 .hyperframes/node_modules/.bin/hyperframes telemetry disable >/dev/null 2>&1; \
  echo "   ✅ HyperFrames prêt (Chrome sera téléchargé au 1er rendu)"
}
if [ "$1" = "--hyperframes" ]; then install_hyperframes; exit 0; fi
install_hyperframes

if [[ " $* " != *" --no-melo "* ]]; then
  echo "🗣  MeloTTS (.venv-melo) — peut prendre quelques minutes la première fois"
  export UV_PYTHON_INSTALL_DIR="$ROOT/.python" UV_CACHE_DIR="$ROOT/.cache/uv"
  export HF_HOME="$ROOT/.cache/hf" NLTK_DATA="$ROOT/.cache/nltk_data"
  UV=".venv/bin/uv"
  [ -d .venv-melo ] || $UV venv -q .venv-melo --python 3.10
  $UV pip install -q --python .venv-melo/bin/python torch torchaudio --index-url https://download.pytorch.org/whl/cpu
  $UV pip install -q --python .venv-melo/bin/python "git+https://github.com/myshell-ai/MeloTTS.git"
  # le dictionnaire japonais complet (500 Mo) est inutile pour le français : on garde la version légère
  $UV pip uninstall -q --python .venv-melo/bin/python unidic 2>/dev/null || true
  .venv-melo/bin/python -c "import nltk; [nltk.download(p, download_dir='$NLTK_DATA', quiet=True) for p in ('cmudict','averaged_perceptron_tagger','averaged_perceptron_tagger_eng')]"
  echo "   téléchargement du modèle français + test..."
  echo '{"text": "Test.", "out": "'"$ROOT/.cache/melo_test.wav"'"}' | .venv-melo/bin/python videoauto/melo_worker.py 2>/dev/null | grep -q OK \
    && echo "   ✅ MeloTTS prêt" || echo "   ⚠️  MeloTTS ne fonctionne pas : Piper sera utilisé à la place"
fi

[ -f .env ] || cp .env.example .env
echo "✅ Installation terminée. Lance : ./run.sh"
echo "   (ElevenLabs en option : mets ta clé dans le fichier .env)"
