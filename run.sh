#!/usr/bin/env bash
# Lance la génération avec le Python du venv (pas besoin d'activer le venv).
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || ./setup.sh
exec .venv/bin/python main.py "$@"
