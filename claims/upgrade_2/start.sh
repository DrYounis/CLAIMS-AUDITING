#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================="
echo "  NPHIES Claims Audit v2.0 — LIVE"
echo "========================================="

# ── Build if needed ──
if [ ! -d "dist" ] || [ ! -f "dist/index.js" ]; then
    echo "Building TypeScript..."
    npm run build
fi

# ── Clean stale Chromium locks ──
rm -f browser-session/Singleton* 2>/dev/null || true

# ── Excel file ──
EXCEL="/Users/lamajawad/Desktop/CLAM/Claim2/LEARN/11821025  - 390548 - NPHIES Filled.xlsx"

echo "File: $(basename "$EXCEL")"
echo "========================================="
echo ""

node dist/index.js --excel "$EXCEL"
