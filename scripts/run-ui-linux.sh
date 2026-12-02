#!/usr/bin/env bash
set -euo pipefail
project="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project"
python_bin="${VOIDAGENT_PYTHON:-python3.12}"
if ! command -v "$python_bin" >/dev/null 2>&1; then echo 'Python 3.12 is required.' >&2; exit 1; fi
if [[ ! -x .venv/bin/python ]]; then "$python_bin" -m venv .venv; fi
if ! .venv/bin/python -c 'import fastapi, uvicorn, playwright, pyautogui' >/dev/null 2>&1; then
  .venv/bin/python -m pip install -e '.[api,browser,desktop]'
fi
export PLAYWRIGHT_BROWSERS_PATH="$project/browsers"
if ! compgen -G "$PLAYWRIGHT_BROWSERS_PATH/chromium-*" >/dev/null; then
  .venv/bin/python -m playwright install chromium
fi
.venv/bin/python -m webbrowser http://127.0.0.1:8765 >/dev/null 2>&1 &
exec .venv/bin/python -m voidagent.gui "$@"
