#!/bin/bash
cd "$(dirname "$0")"
echo "🏥 Starting NPHIES Audit Dashboard..."
npm run dashboard &
sleep 3
open "http://localhost:3456/status.html"
