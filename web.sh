#!/usr/bin/env bash
# Lance l'interface web locale (http://127.0.0.1:7860) et l'ouvre dans le navigateur.
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || ./setup.sh
exec .venv/bin/python main.py --web "$@"
