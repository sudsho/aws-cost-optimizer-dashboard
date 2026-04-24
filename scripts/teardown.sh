#!/usr/bin/env bash
# Tears down all infrastructure created by terraform apply.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$ROOT_DIR/terraform"

echo "WARNING: This will destroy ALL resources for this project."
read -p "Type 'destroy' to confirm: " confirm
if [ "$confirm" != "destroy" ]; then
  echo "Aborted."
  exit 1
fi

terraform destroy -auto-approve

# Clean up local zip artifacts
rm -rf "$ROOT_DIR/lambda"/*.zip
rm -rf "$ROOT_DIR/terraform/.dist"

echo "Teardown complete."
