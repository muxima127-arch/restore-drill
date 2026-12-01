#!/usr/bin/env bash
# Fails unless the demo log shows scenarios valid, truncated, missing exiting 0, 1, 1.
# Usage: bash examples/check_demo_exit_codes.sh demo-out-log.txt
set -eu
log="${1:?usage: check_demo_exit_codes.sh <demo log>}"
got="$(grep '^exit code: ' "$log" | sed 's/^exit code: //' | tr '\n' ' ')"
if [ "$got" != "0 1 1 " ]; then
  echo "unexpected demo exit codes: '${got}' (expected '0 1 1 ')" >&2
  exit 1
fi
echo "demo exit codes ok: 0 1 1"
