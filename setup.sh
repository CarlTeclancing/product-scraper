#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python3 -m venv scraping-engine/.venv
scraping-engine/.venv/bin/python -m pip install -r scraping-engine/requirements.txt
(cd frontend && npm install && npm run build)
(cd backend && npm install)
