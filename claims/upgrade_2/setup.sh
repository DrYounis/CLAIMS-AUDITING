#!/usr/bin/env bash
set -euo pipefail

echo "========================================="
echo "  NPHIES Claims Audit v2.0 — Setup (Mac)"
echo "========================================="

echo ""
echo "[1/3] Installing npm dependencies..."
npm install

echo ""
echo "[2/3] Installing Playwright Chromium..."
npx playwright install

echo ""
echo "[3/3] Building TypeScript..."
npm run build

echo ""
echo "========================================="
echo "  Setup complete!"
echo "========================================="
echo ""
echo "Next steps:"
echo "  1. Copy .env.example to .env and fill in your credentials"
echo "  2. Run: ./run.sh /path/to/claims.xlsx"
echo ""
