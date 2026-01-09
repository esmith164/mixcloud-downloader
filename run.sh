#!/bin/bash

# Convenience script to run M3U8 downloader with virtual environment

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "❌ Virtual environment not found. Please run ./setup.sh first."
    exit 1
fi

# Activate virtual environment and run the script
source venv/bin/activate
python3 m3u8_downloader.py "$@"