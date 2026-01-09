#!/bin/bash

# M3U8 Downloader Setup Script
# This script creates a virtual environment and installs dependencies

echo "🚀 Setting up M3U8 Downloader..."

# Check if Python3 is installed
if ! command -v python3 &> /dev/null; then
    echo "❌ Python3 is required but not installed. Please install Python3."
    exit 1
fi

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "🔧 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment and install dependencies
echo "📦 Installing Python dependencies in virtual environment..."
source venv/bin/activate
pip install -r requirements.txt

# Check if ffmpeg is installed
if ! command -v ffmpeg &> /dev/null; then
    echo "⚠️  ffmpeg is not installed. The script requires ffmpeg to combine and convert audio segments."
    echo "   Please install ffmpeg:"
    echo "   - macOS: brew install ffmpeg"
    echo "   - Ubuntu/Debian: sudo apt install ffmpeg"
    echo "   - Windows: Download from https://ffmpeg.org/download.html"
    echo ""
fi

echo "✅ Setup complete!"
echo ""
echo "🎵 Usage Examples:"
echo "   First, activate the virtual environment:"
echo "   source venv/bin/activate"
echo ""
echo "   Basic usage (saves to ./downloads/ by default):"
echo "   python3 m3u8_downloader.py 'https://audio.mixcloud.stream/secure/hls/4/7/d/7/bad2-ba36-4b6b-889d-d873c74b5a21.m4a/streamindex-a1.m3u8'"
echo ""
echo "   With custom output directory:"
echo "   python3 m3u8_downloader.py 'https://example.com/playlist.m3u8' -d '/path/to/outputs'"
echo ""
echo "   With custom filename in default directory:"
echo "   python3 m3u8_downloader.py 'https://example.com/playlist.m3u8' -o 'my_audio.mp3'"
echo ""
echo "   Show help:"
echo "   python3 m3u8_downloader.py --help"
echo ""
echo "💡 Tip: You can also use './run.sh' to automatically activate venv and run the script"