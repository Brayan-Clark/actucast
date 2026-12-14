#!/usr/bin/env bash
# Vidéo d'actu quotidienne, 100 % automatique : recherche -> script -> vidéo (-> YouTube si --publish).
#   ./daily.sh                     thème tech_ia, 16:9 + 9:16, rendu motion design
#   ./daily.sh science --publish   autre thème, puis publication (non répertoriée)
# Pour le lancer tous les jours à 8h : crontab -e, puis ajoute la ligne :
#   0 8 * * * /chemin/vers/video-auto/daily.sh >> /chemin/vers/video-auto/output/daily.log 2>&1
cd "$(dirname "$0")"
# cron a un PATH minimal : on ajoute les dossiers de node, claude et gemini-api
export PATH="$HOME/.local/bin:$HOME/.config/FlyEnv/env/node/bin:$(dirname "$(command -v node 2>/dev/null || echo /usr/local/bin/node)"):/usr/local/bin:/usr/bin:/bin:$PATH"
TOPIC="${1:-tech_ia}"
shift 2>/dev/null
exec ./run.sh --news "$TOPIC" --format 16:9,9:16 "$@"
