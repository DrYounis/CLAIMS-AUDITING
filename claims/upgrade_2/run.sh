#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <path-to-excel-file> [options...]"
  echo ""
  echo "Options:"
  echo "  --headless     Run browser in headless mode (default)"
  echo "  --dry-run      Skip NPHIES portal, generate CSV from Excel only"
  echo "  --skip-pdf     Skip downloading/analyzing PDF attachments"
  echo "  --limit <n>    Process only first N unique bundles"
  echo ""
  echo "Examples:"
  echo "  $0 /path/to/claims.xlsx"
  echo "  $0 /path/to/claims.xlsx --limit 5 --skip-pdf"
  echo "  $0 /path/to/claims.xlsx --dry-run"
  exit 1
fi

EXCEL_PATH="$1"
shift

echo "========================================="
echo "  NPHIES Claims Audit v2.0 — Running"
echo "========================================="
echo ""
echo "  Excel file : $EXCEL_PATH"
echo "  Options    : $*"
echo "  Sample files: data/"
echo ""

node dist/index.js --excel "$EXCEL_PATH" --headless "$@"
