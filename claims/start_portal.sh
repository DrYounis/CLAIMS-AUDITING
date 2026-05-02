#!/bin/bash
# CCHI Claims Audit Portal — Launcher
# Run this from your Desktop or home folder to avoid macOS permission issues

cd /Volumes/Elements/claims
export PYTHONPATH="/Volumes/Elements/claims"

echo ""
echo "============================================"
echo "  CCHI Claims Audit Portal"
echo "  http://localhost:8080"
echo "============================================"
echo ""

python3 -m uvicorn server:app --host 127.0.0.1 --port 8080
