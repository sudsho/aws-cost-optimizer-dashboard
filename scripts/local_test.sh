#!/usr/bin/env bash
# Run unit tests for the Lambda functions locally.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$ROOT_DIR/lambda"

echo "==> Installing test dependencies"
pip install --quiet pytest moto[ce,dynamodb,sns,bedrock] boto3

for fn in cost_collector cost_analyzer recommendations api; do
  if [ -d "$fn/tests" ]; then
    echo "==> Testing $fn"
    pushd "$fn" > /dev/null
    python -m pytest tests/ -v
    popd > /dev/null
  fi
done

echo "All tests passed."
