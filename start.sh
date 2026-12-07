#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
(cd scraping-engine && exec .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000) &
engine=$!
trap 'kill "$engine" 2>/dev/null || true' EXIT
(cd backend && npm start)
