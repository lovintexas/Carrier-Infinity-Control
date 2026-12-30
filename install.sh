#!/bin/sh
set -eu
cd "$(dirname "$0")"
SKIP_CYTHON=1 python3 -m pip install --user -r requirements.txt
