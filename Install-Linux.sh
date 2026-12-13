#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python3 desktop/setup_q2.py "$@"
