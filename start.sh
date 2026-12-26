#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -f ".env" ]; then
  echo "[INFO] .env not found, creating from .env.example ..."
  cp .env.example .env
fi

if [ ! -d ".venv" ]; then
  echo "[INFO] Creating Python virtual environment .venv ..."
  python3 -m venv .venv
fi

echo "[INFO] Installing/checking dependencies ..."
.venv/bin/pip install -r requirements.txt --disable-pip-version-check

echo "[INFO] Starting Hyperliquid Quant Starter (http://127.0.0.1:8090) ..."
exec .venv/bin/python run_demo.py
