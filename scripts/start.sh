#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f .env ]]; then
  echo "Error: .env is missing. Run: cp .env.example .env" >&2
  exit 1
fi

docker compose config --quiet
docker compose up --build -d
docker compose ps
