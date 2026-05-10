#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
rm -f browser-session/Singleton* 2>/dev/null || true
node dist/index.js --excel "/Users/lamajawad/Desktop/CLAM/Claim2/LEARN/11821025  - 390548 - NPHIES Filled.xlsx" --wet
