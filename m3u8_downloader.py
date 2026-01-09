#!/usr/bin/env python3
"""
M3U8 Downloader Script

This script downloads M3U8 playlists, fetches all video/audio segments,
and combines them into a single MP3 file.

Usage:
    python m3u8_downloader.py <m3u8_url> [output_filename]

Example:
    python m3u8_downloader.py "https://audio.mixcloud.stream/secure/hls/4/7/d/7/bad2-ba36-4b6b-889d-d873c74b5a21.m4a/streamindex-a1.m3u8" "mixcloud_audio.mp3"
"""

import os
import sys
import requests
import subprocess
import tempfile
import argparse
from urllib.parse import urljoin, urlparse
from pathlib import Path
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

class M3U8Downloader:
    def __init__(self, m3u8_url, output_filename=None, temp_dir=None, max_workers=8, output_dir=None):
        self.m3u8_url = m3u8_url
        self.output_dir = output_dir or os.path.join(os.path.dirname(__file__), 'downloads')
        self.output_filename = output_filename or self._generate_output_filename()
        self.temp_dir = temp_dir or tempfile.mkdtemp(prefix="m3u8_download_")
        self.max_workers = max_workers
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        })
        self.print_lock = Lock()  # For thread-safe printing
        
    def _generate_output_filename(self):
        """Generate output filename based on URL or timestamp."""
        parsed_url = urlparse(self.m3u8_url)
        base_name = os.path.basename(parsed_url.path)
        if base_name and base_name.endswith('.m3u8'):
            base_name = base_name[:-5]  # Remove .m3u8 extension
        elif base_name:
            base_name = os.path.splitext(base_name)[0]
        else:
            base_name = f"download_{int(time.time())}"
        
        # Create output directory if it doesn't exist
        os.makedirs(self.output_dir, exist_ok=True)
        
        return os.path.join(self.output_dir, f"{base_name}.mp3")
    
    def download_playlist(self):
        """Download and parse the M3U8 playlist."""
        print(f"Downloading playlist from: {self.m3u8_url}")
        
        try:
            response = self.session.get(self.m3u8_url)
            response.raise_for_status()
            return response.text
        except requests.exceptions.RequestException as e:
            raise Exception(f"Failed to download playlist: {e}")
    
    def parse_playlist(self, content):
        """Parse M3U8 content and extract segment URLs."""
        segments = []
        base_url = self.m3u8_url.rsplit('/', 1)[0] + '/'
        
        lines = content.strip().split('\n')
        
        # Check if this is a master playlist (contains EXT-X-STREAM-INF)
        if any('#EXT-X-STREAM-INF' in line for line in lines):
            # This is a master playlist, find the media playlist
            for i, line in enumerate(lines):
                if '#EXT-X-STREAM-INF' in line:
                    # The next non-comment line should be the media playlist URL
                    for j in range(i + 1, len(lines)):
                        if not lines[j].startswith('#') and lines[j].strip():
                            media_playlist_url = urljoin(base_url, lines[j].strip())
                            print(f"Found media playlist: {media_playlist_url}")
                            # Download the media playlist
                            media_content = self.download_media_playlist(media_playlist_url)
                            return self.parse_media_playlist(media_content, media_playlist_url)
                            
        else:
            # This is already a media playlist
            return self.parse_media_playlist(content, self.m3u8_url)
    
    def download_media_playlist(self, url):
        """Download media playlist."""
        response = self.session.get(url)
        response.raise_for_status()
        return response.text
    
    def parse_media_playlist(self, content, playlist_url):
        """Parse media playlist and extract segment URLs."""
        segments = []
        base_url = playlist_url.rsplit('/', 1)[0] + '/'
        
        lines = content.strip().split('\n')
        
        for line in lines:
            line = line.strip()
            if line and not line.startswith('#'):
                # This is a segment URL
                if line.startswith('http'):
                    segment_url = line
                else:
                    segment_url = urljoin(base_url, line)
                segments.append(segment_url)
        
        print(f"Found {len(segments)} segments to download")
        return segments
    
    def download_segments(self, segments):
        """Download all segments to temporary directory using parallel downloads."""
        segment_files = [None] * len(segments)  # Maintain order
        completed_count = 0
        
        print(f"Downloading segments using {self.max_workers} parallel connections...")
        
        def download_single_segment(i, segment_url):
            """Download a single segment."""
            nonlocal completed_count
            
            try:
                response = self.session.get(segment_url, stream=True, timeout=30)
                response.raise_for_status()
                
                # Determine file extension from URL or content type
                parsed_url = urlparse(segment_url)
                filename = os.path.basename(parsed_url.path)
                if not filename or '.' not in filename:
                    # Try to determine extension from content type
                    content_type = response.headers.get('content-type', '')
                    if 'mp4' in content_type or 'm4a' in content_type:
                        filename = f"segment_{i+1:04d}.m4a"
                    elif 'webm' in content_type:
                        filename = f"segment_{i+1:04d}.webm"
                    elif 'ts' in content_type or segment_url.endswith('.ts'):
                        filename = f"segment_{i+1:04d}.ts"
                    else:
                        filename = f"segment_{i+1:04d}.m4a"  # Default to m4a
                
                segment_path = os.path.join(self.temp_dir, filename)
                
                with open(segment_path, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                
                with self.print_lock:
                    completed_count += 1
                    if completed_count % 10 == 0 or completed_count <= 10:
                        print(f"Downloaded {completed_count}/{len(segments)} segments")
                
                return i, segment_path
                
            except Exception as e:
                with self.print_lock:
                    print(f"Warning: Failed to download segment {i+1}: {e}")
                return i, None
        
        # Download segments in parallel
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit all download tasks
            future_to_index = {executor.submit(download_single_segment, i, segment_url): i 
                             for i, segment_url in enumerate(segments)}
            
            # Collect results
            for future in as_completed(future_to_index):
                i, segment_path = future.result()
                if segment_path:
                    segment_files[i] = segment_path
        
        # Filter out None values (failed downloads) while maintaining order
        successful_files = [f for f in segment_files if f is not None]
        
        print(f"Downloaded {len(successful_files)} segments successfully")
        return successful_files
    
    def combine_segments(self, segment_files):
        """Combine segments into a single MP3 file using direct TS concatenation then conversion."""
        if not segment_files:
            raise Exception("No segments to combine")
        
        print(f"Combining {len(segment_files)} segments into: {self.output_filename}")
        
        # Check if ffmpeg is available
        try:
            subprocess.run(['ffmpeg', '-version'], capture_output=True, check=True)
        except (subprocess.CalledProcessError, FileNotFoundError):
            raise Exception("ffmpeg is not installed or not available in PATH. Please install ffmpeg to continue.")
        
        # Check if we have TS files that can be directly concatenated
        ts_files = [f for f in segment_files if f.endswith('.ts')]
        
        if ts_files and len(ts_files) == len(segment_files):
            # All files are TS - use direct concatenation
            print("Detected TS files - using direct concatenation method...")
            temp_ts = os.path.join(self.temp_dir, 'combined.ts')
            
            try:
                # Concatenate TS files directly (binary concatenation)
                print("Concatenating TS files...")
                with open(temp_ts, 'wb') as outfile:
                    for i, ts_file in enumerate(segment_files):
                        if i % 50 == 0:  # Progress update
                            print(f"Concatenating segment {i+1}/{len(segment_files)}")
                        with open(ts_file, 'rb') as infile:
                            outfile.write(infile.read())
                
                print("TS concatenation complete, converting to MP3...")
                
                # Convert TS to MP3 directly with simpler settings
                cmd = [
                    'ffmpeg',
                    '-i', temp_ts,
                    '-acodec', 'libmp3lame',
                    '-b:a', '128k',
                    '-y',
                    self.output_filename
                ]
                
                try:
                    result = subprocess.run(cmd, check=True, capture_output=False)  # Show output for debugging
                    print(f"Successfully created: {self.output_filename}")
                    
                    # Clean up temp file
                    os.remove(temp_ts)
                    return
                except subprocess.CalledProcessError as e:
                    print(f"Standard MP3 conversion failed (exit code {e.returncode}), trying basic conversion...")
                    
                    # Try even simpler conversion
                    cmd_simple = [
                        'ffmpeg',
                        '-i', temp_ts,
                        '-acodec', 'mp3',
                        '-y',
                        self.output_filename
                    ]
                    
                    try:
                        result = subprocess.run(cmd_simple, check=True, capture_output=False)
                        print(f"Successfully created: {self.output_filename}")
                        
                        # Clean up temp file
                        os.remove(temp_ts)
                        return
                    except subprocess.CalledProcessError as e:
                        print(f"Simple MP3 conversion also failed, keeping TS file as backup...")
                        # Rename TS to MP3 as final fallback
                        backup_name = os.path.splitext(self.output_filename)[0] + '_backup.ts'
                        os.rename(temp_ts, backup_name)
                        print(f"TS file saved as: {backup_name}")
                        print("You can manually convert this TS file to MP3 using: ffmpeg -i backup.ts output.mp3")
                
            except subprocess.CalledProcessError as e:
                print(f"TS conversion failed, trying alternative approach...")
                # Clean up temp file if it exists
                if os.path.exists(temp_ts):
                    os.remove(temp_ts)
        
        # Fallback to ffmpeg-based methods for non-TS files or if TS method fails
        print("Using ffmpeg concatenation method...")
        
        # Create a file list for ffmpeg
        filelist_path = os.path.join(self.temp_dir, 'filelist.txt')
        with open(filelist_path, 'w') as f:
            for segment_file in segment_files:
                # Escape single quotes and backslashes for ffmpeg
                escaped_path = segment_file.replace("'", "'\"'\"'").replace("\\", "\\\\")
                f.write(f"file '{escaped_path}'\n")
        
        # Try different combination methods
        success = False
        temp_output = self.output_filename + '.temp'
        
        # Method 1: Try concat with copy (fastest but might fail)
        print("Attempting fast concatenation...")
        cmd_copy = [
            'ffmpeg',
            '-f', 'concat',
            '-safe', '0',
            '-i', filelist_path,
            '-c', 'copy',
            '-y',
            temp_output
        ]
        
        try:
            result = subprocess.run(cmd_copy, capture_output=True, check=True)
            success = True
            print("Fast concatenation successful")
        except subprocess.CalledProcessError as e:
            print(f"Fast concatenation failed (exit code {e.returncode}), trying re-encoding...")
            
            # Method 2: Re-encode everything to ensure compatibility
            cmd_reencode = [
                'ffmpeg',
                '-f', 'concat',
                '-safe', '0',
                '-i', filelist_path,
                '-acodec', 'libmp3lame',
                '-ab', '128k',
                '-ar', '44100',
                '-y',
                temp_output
            ]
            
            try:
                result = subprocess.run(cmd_reencode, capture_output=True, check=True)
                success = True
                print("Re-encoding successful")
            except subprocess.CalledProcessError as e:
                # Method 3: Try with MP2 format as final fallback
                print(f"MP3 encoding failed (exit code {e.returncode}), trying MP2 format...")
                mp2_output = os.path.splitext(self.output_filename)[0] + '.mp2'
                cmd_mp2 = [
                    'ffmpeg',
                    '-f', 'concat',
                    '-safe', '0',
                    '-i', filelist_path,
                    '-acodec', 'mp2',
                    '-ab', '128k',
                    '-ar', '44100',
                    '-f', 'mp2',
                    '-y',
                    mp2_output
                ]
                
                try:
                    result = subprocess.run(cmd_mp2, capture_output=True, check=True)
                    # Rename MP2 to MP3 (it will still be MP2 format but with .mp3 extension)
                    if os.path.exists(mp2_output):
                        if os.path.exists(self.output_filename):
                            os.remove(self.output_filename)
                        os.rename(mp2_output, self.output_filename)
                        success = True
                        print("MP2 encoding successful (saved as .mp3 - note: larger file size)")
                except subprocess.CalledProcessError as e:
                    # Print ffmpeg error for debugging
                    stderr_output = e.stderr.decode('utf-8') if e.stderr else 'No error output'
                    raise Exception(f"All ffmpeg methods failed. Last error (exit code {e.returncode}): {stderr_output}")
        
        if success:
            # Move temp file to final location if using temp file
            if os.path.exists(temp_output):
                if os.path.exists(self.output_filename):
                    os.remove(self.output_filename)
                os.rename(temp_output, self.output_filename)
            
            if os.path.exists(self.output_filename):
                print(f"Successfully created: {self.output_filename}")
            else:
                raise Exception("ffmpeg completed but output file not found")
        else:
            raise Exception("Failed to combine segments with any method")
    
    def _is_mp3_file(self, filepath):
        """Check if file is actually an MP3 file by reading its header."""
        try:
            with open(filepath, 'rb') as f:
                header = f.read(3)
                return header == b'ID3' or header[:2] == b'\xff\xfb'
        except:
            return False
    
    def cleanup(self):
        """Clean up temporary files."""
        try:
            import shutil
            shutil.rmtree(self.temp_dir)
            print(f"Cleaned up temporary directory: {self.temp_dir}")
        except Exception as e:
            print(f"Warning: Failed to cleanup temporary directory: {e}")
    
    def download(self):
        """Main download process."""
        try:
            # Download and parse playlist
            playlist_content = self.download_playlist()
            segments = self.parse_playlist(playlist_content)
            
            if not segments:
                raise Exception("No segments found in playlist")
            
            # Download segments
            segment_files = self.download_segments(segments)
            
            if not segment_files:
                raise Exception("No segments downloaded successfully")
            
            # Combine segments
            self.combine_segments(segment_files)
            
            # Cleanup
            self.cleanup()
            
            return self.output_filename
            
        except Exception as e:
            self.cleanup()
            raise e


def main():
    parser = argparse.ArgumentParser(description='Download M3U8 playlist and convert to MP3')
    parser.add_argument('url', help='M3U8 playlist URL')
    parser.add_argument('-o', '--output', help='Output filename (default: auto-generated)')
    parser.add_argument('-d', '--output-dir', help='Output directory for downloads (default: ./downloads)')
    parser.add_argument('--temp-dir', help='Temporary directory for segments (default: system temp)')
    parser.add_argument('--max-workers', type=int, default=8, help='Maximum parallel downloads (default: 8)')
    
    args = parser.parse_args()
    
    # Handle output filename - if provided, ensure it goes to output directory unless it's already a full path
    output_filename = args.output
    if output_filename and not os.path.isabs(output_filename):
        output_dir = args.output_dir or os.path.join(os.path.dirname(__file__), 'downloads')
        os.makedirs(output_dir, exist_ok=True)
        output_filename = os.path.join(output_dir, output_filename)
    
    try:
        downloader = M3U8Downloader(args.url, output_filename, args.temp_dir, args.max_workers, args.output_dir)
        output_file = downloader.download()
        print(f"\n✅ Download completed successfully!")
        print(f"Output file: {os.path.abspath(output_file)}")
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()