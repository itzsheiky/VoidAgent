#!/usr/bin/env bash
set -euo pipefail
project="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project"
python_bin="${VOIDAGENT_PYTHON:-python3.12}"
if ! command -v "$python_bin" >/dev/null 2>&1; then
  echo "Python 3.12 is required (or set VOIDAGENT_PYTHON)." >&2
  exit 1
fi
if [[ ! -x .venv/bin/python ]]; then "$python_bin" -m venv .venv; fi
if ! .venv/bin/python -c 'import httpx, pydantic, psutil, fastapi, playwright, pyautogui' >/dev/null 2>&1; then
  .venv/bin/python -m pip install -e '.[api,browser,desktop]'
fi
export PLAYWRIGHT_BROWSERS_PATH="$project/browsers"
if [[ ! -d "$PLAYWRIGHT_BROWSERS_PATH" ]]; then .venv/bin/python -m playwright install chromium; fi
exec .venv/bin/python -m voidagent "$@"
