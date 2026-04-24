#!/usr/bin/env bash
# Packages each Lambda function as a deployable zip.
# Run before `terraform apply`.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LAMBDA_DIR="$ROOT_DIR/lambda"

cd "$LAMBDA_DIR"

for fn in cost_collector cost_analyzer recommendations api; do
  echo "==> Packaging $fn"
  pushd "$fn" > /dev/null

  # Install dependencies into a build dir if requirements.txt has more than just boto3
  if grep -qE "^(?!boto3|botocore|#)" requirements.txt 2>/dev/null; then
    rm -rf build
    mkdir -p build
    pip install --target build -r requirements.txt --quiet
    cp -r *.py build/
    pushd build > /dev/null
    zip -qr "../../$fn.zip" .
    popd > /dev/null
    rm -rf build
  else
    # boto3 is in the runtime - just zip the .py files
    zip -qr "../$fn.zip" *.py
  fi

  popd > /dev/null
  echo "    -> $LAMBDA_DIR/$fn.zip"
done

echo ""
echo "All Lambda packages ready."
