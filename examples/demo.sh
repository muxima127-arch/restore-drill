#!/usr/bin/env bash
# Three-scenario demo. ENGINE=docker (default, needs a Docker daemon) or ENGINE=simulated.
# Usage: ENGINE=simulated bash examples/demo.sh
set -u
ENGINE="${ENGINE:-docker}"
OUT="${OUT:-demo-out}"
RD="${RD:-restore-drill}"
rm -rf "$OUT" && mkdir -p "$OUT"
rc=0

$RD backup --engine "$ENGINE" --seed examples/seed_valid.sql --out "$OUT/valid.dump" || exit 3
$RD backup --engine "$ENGINE" --seed examples/seed_missing_records.sql --out "$OUT/missing.dump" || exit 3
size=$(wc -c < "$OUT/valid.dump")
head -c $((size / 2)) "$OUT/valid.dump" > "$OUT/truncated.dump"

for name in valid truncated missing; do
  echo
  echo "=== scenario: $name ==="
  $RD verify --engine "$ENGINE" --backup "$OUT/$name.dump" \
    --manifest examples/manifest.json --report "$OUT/$name.report.json"
  echo "exit code: $?"
done
