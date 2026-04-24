#!/usr/bin/env bash
# End-to-end deploy: package lambdas, then terraform apply.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> 1. Packaging Lambda functions"
"$ROOT_DIR/scripts/package_lambdas.sh"

echo ""
echo "==> 2. Terraform init"
cd "$ROOT_DIR/terraform"
terraform init -upgrade

echo ""
echo "==> 3. Terraform plan"
terraform plan -out=tfplan

echo ""
read -p "Apply this plan? [y/N] " -n 1 -r
echo ""
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
  echo "Aborted."
  exit 1
fi

echo ""
echo "==> 4. Terraform apply"
terraform apply tfplan
rm -f tfplan

echo ""
echo "==> Deployment complete."
echo ""
terraform output deployment_summary
