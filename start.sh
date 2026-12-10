#!/usr/bin/env bash
set -e
cd -- "$(dirname -- "$0")"

if [ ! -x venv/bin/python ]; then
    python3 -m venv venv
fi
venv/bin/python -m pip install -q -r requirements.txt

if [ ! -f dist/index.html ]; then
    if ! command -v npm >/dev/null; then
        echo "请安装 Node.js，然后重新运行以构建网页工作台。" >&2
        exit 1
    fi
    if [ ! -d frontend/node_modules ]; then
        npm --prefix frontend ci
    fi
    npm --prefix frontend run build
fi

exec venv/bin/python ocs_ai_answerer_advanced.py
