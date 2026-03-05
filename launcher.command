#!/bin/bash
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$DIR"

echo "======================================"
echo " Starting Fielding Assistant...       "
echo "======================================"

# 1. Pull latest changes from the repository
echo "🔄 Checking for updates..."
git pull origin main || echo "⚠️  Could not check for updates. Starting with current version."

# Check if python3 is installed
if ! command -v python3 &> /dev/null
then
    echo "❌ error: python3 is required but was not found. Please follow the setup guide to install python3."
    exit 1
fi

# 2. Check and Create Virtual Environment
if [ ! -d "venv" ]; then
    echo "📦 First time setup: Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
source venv/bin/activate

# 3. Install/Update requirements quietly
echo "⬇️ Verifying dependencies..."
pip install -r requirements.txt > /dev/null 2>&1

# 4. Open the browser in the background (give the server 2 seconds to start)
(sleep 2 && open http://localhost:8000) &

# Start the server
echo "🚀 Server starting at http://localhost:8000"
python3 app.py
