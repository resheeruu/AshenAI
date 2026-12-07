#!/bin/bash
# Auto-update code from GitHub on every start
# This ensures the server always runs the latest code

cd /app || exit 1

# python:3.12-slim ships without git. Skip the update instead of failing noisily
# on every boot; CMD still goes on to start the bot.
if ! command -v git >/dev/null 2>&1; then
    echo "git is not installed in this image - skipping the update check."
    exit 0
fi

echo "Checking for code updates from GitHub..."

# Fetch latest from GitHub
git fetch origin main

# Get current commit and remote commit
LOCAL_COMMIT=$(git rev-parse HEAD)
REMOTE_COMMIT=$(git rev-parse origin/main)

echo "Local commit: $LOCAL_COMMIT"
echo "Remote commit: $REMOTE_COMMIT"

if [ "$LOCAL_COMMIT" != "$REMOTE_COMMIT" ]; then
    echo "Code update detected! Pulling latest changes..."
    git pull origin main
    
    # Reinstall Python dependencies
    echo "Installing Python dependencies..."
    pip install -r requirements.txt --quiet 2>/dev/null || pip install -r requirements.txt
    
    echo "=== Update Complete ==="
    echo "Running AshenAI bot with latest code..."
    echo ""
    
    # Optionally restart the bot process
    # python3 main.py
else
    echo "Running with latest code (no updates available)"
fi
