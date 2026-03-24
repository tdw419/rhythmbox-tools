#!/usr/bin/env python3
"""
iTunes Library to Rhythmbox Converter

Converts iTunes Music Library.xml to Rhythmbox's rhythmdb.xml format.
Handles Windows to Linux path conversion and preserves metadata.
"""

import plistlib
import xml.etree.ElementTree as ET
from xml.dom import minidom
from urllib.parse import unquote, urlparse, quote
from pathlib import Path
from datetime import datetime
import argparse
import sys
import os
import re
import time
from typing import Optional


class iTunesToRhythmboxConverter:
    """Converts iTunes library XML to Rhythmbox format."""

    # Map iTunes file types to Rhythmbox media types
    MEDIA_TYPES = {
        'MPEG audio file': 'audio/mpeg',
        'AAC audio file': 'audio/mp4',
        'WAV audio file': 'audio/wav',
        'AIFF audio file': 'audio/aiff',
        'Apple Lossless audio file': 'audio/mp4',
        'Protected AAC audio file': 'audio/mp4',
        'Purchased AAC audio file': 'audio/mp4',
        'MPEG-4 video file': 'video/mp4',
        'QuickTime movie file': 'video/quicktime',
    }

    def __init__(self, path_mappings: Optional[dict] = None):
        """
        Initialize converter with optional path mappings.

        Args:
            path_mappings: Dict mapping Windows paths to Linux paths
                          e.g., {'C:/zion/': '/home/jericho/zion/'}
        """
        self.path_mappings = path_mappings or {}
        self.stats = {
            'total': 0,
            'converted': 0,
            'skipped': 0,
            'missing_file': 0,
            'errors': 0
        }

    def convert_path(self, itunes_path: str) -> str:
        """
        Convert iTunes file URL to Linux file path with proper URL encoding.

        Args:
            itunes_path: iTunes location URL (e.g., file://localhost/C:/...)

        Returns:
            Converted file URI for Rhythmbox (URL-encoded)
        """
        if itunes_path.startswith('file://'):
            # Remove file:// prefix
            path = itunes_path[7:]
            # Remove localhost/ if present
            if path.startswith('localhost/'):
                path = path[10:]

            # URL decode first (iTunes paths are already encoded)
            path = unquote(path)

            # Apply path mappings
            for old_prefix, new_prefix in self.path_mappings.items():
                if path.lower().startswith(old_prefix.lower()):
                    path = new_prefix + path[len(old_prefix):]
                    break

            # Normalize path separators
            path = path.replace('\\', '/')

            # Re-encode for Rhythmbox: encode each path component separately
            # to preserve '/' separators
            parts = path.split('/')
            encoded_parts = [quote(part, safe='') for part in parts]
            encoded_path = '/'.join(encoded_parts)

            return f'file://{encoded_path}'

        return itunes_path

    def get_linux_path(self, itunes_path: str) -> Optional[str]:
        """Get the actual Linux filesystem path (unencoded) for mtime lookup."""
        if itunes_path.startswith('file://'):
            path = itunes_path[7:]
            if path.startswith('localhost/'):
                path = path[10:]
            path = unquote(path)
            for old_prefix, new_prefix in self.path_mappings.items():
                if path.lower().startswith(old_prefix.lower()):
                    path = new_prefix + path[len(old_prefix):]
                    break
            path = path.replace('\\', '/')
            return path
        return None

    def get_media_type(self, kind: str) -> str:
        """Get Rhythmbox media type from iTunes kind."""
        return self.MEDIA_TYPES.get(kind, 'application/octet-stream')

    def itunes_rating_to_stars(self, rating: int) -> int:
        """Convert iTunes rating (0-100) to star rating (0-5)."""
        if rating is None:
            return 0
        return round(rating / 20)

    def convert_track(self, track_id: str, track_data: dict) -> Optional[ET.Element]:
        """
        Convert a single iTunes track to Rhythmbox entry.

        Args:
            track_id: iTunes track ID
            track_data: Track metadata dict

        Returns:
            Rhythmbox entry element or None if track should be skipped
        """
        # Skip non-file tracks (streams, etc.)
        if track_data.get('Track Type') != 'File':
            self.stats['skipped'] += 1
            return None

        location = track_data.get('Location', '')
        if not location:
            self.stats['skipped'] += 1
            return None

        # Create entry element
        entry = ET.Element('entry')
        entry.set('type', 'song')

        # Title (required)
        title = ET.SubElement(entry, 'title')
        title.text = track_data.get('Name', 'Unknown')

        # Artist
        if track_data.get('Artist'):
            artist = ET.SubElement(entry, 'artist')
            artist.text = track_data['Artist']

        # Album
        if track_data.get('Album'):
            album = ET.SubElement(entry, 'album')
            album.text = track_data['Album']

        # Genre
        if track_data.get('Genre'):
            genre = ET.SubElement(entry, 'genre')
            genre.text = track_data['Genre']

        # Track number
        if track_data.get('Track Number'):
            track_num = ET.SubElement(entry, 'track-number')
            track_num.text = str(track_data['Track Number'])

        # Duration (in seconds)
        if track_data.get('Total Time'):
            duration = ET.SubElement(entry, 'duration')
            duration.text = str(track_data['Total Time'] // 1000)

        # File size
        if track_data.get('Size'):
            size = ET.SubElement(entry, 'file-size')
            size.text = str(track_data['Size'])

        # Location (converted path, URL-encoded)
        loc_elem = ET.SubElement(entry, 'location')
        loc_elem.text = self.convert_path(location)

        # mtime - file modification time
        linux_path = self.get_linux_path(location)
        if linux_path and os.path.exists(linux_path):
            mtime_elem = ET.SubElement(entry, 'mtime')
            mtime_elem.text = str(int(os.path.getmtime(linux_path)))
        else:
            mtime_elem = ET.SubElement(entry, 'mtime')
            mtime_elem.text = '0'

        # Media type
        media_type = ET.SubElement(entry, 'media-type')
        media_type.text = self.get_media_type(track_data.get('Kind', ''))

        # Bitrate
        if track_data.get('Bit Rate'):
            bitrate = ET.SubElement(entry, 'bitrate')
            bitrate.text = str(track_data['Bit Rate'])

        # Date - Rhythmbox uses Julian day number, not year
        if track_data.get('Year'):
            # Convert year to approximate Julian day (days since a reference)
            # Rhythmbox stores date as Julian day number
            year_raw = str(track_data['Year'])
            # Handle date-like values (e.g., '1/1/2005')
            if '/' in year_raw:
                try:
                    year = int(year_raw.split('/')[-1])
                except ValueError:
                    year = 0
            else:
                try:
                    year = int(year_raw)
                except ValueError:
                    year = 0
            # Julian day for Jan 1 of that year (approximate: year * 365.25)
            julian_day = int((year - 1) * 365.25 + 1)
            date_elem = ET.SubElement(entry, 'date')
            date_elem.text = str(julian_day)
        else:
            date_elem = ET.SubElement(entry, 'date')
            date_elem.text = '0'

        # Date added as first-seen (Unix timestamp)
        now = int(time.time())
        if track_data.get('Date Added'):
            date_added = track_data['Date Added']
            if isinstance(date_added, datetime):
                first_seen = ET.SubElement(entry, 'first-seen')
                first_seen.text = str(int(date_added.timestamp()))
        else:
            first_seen = ET.SubElement(entry, 'first-seen')
            first_seen.text = str(now)

        # last-seen
        last_seen = ET.SubElement(entry, 'last-seen')
        last_seen.text = str(now)

        # Last played (Unix timestamp)
        if track_data.get('Play Date UTC'):
            last_played = track_data['Play Date UTC']
            if isinstance(last_played, datetime):
                last_played_elem = ET.SubElement(entry, 'last-played')
                last_played_elem.text = str(int(last_played.timestamp()))

        # Play count
        if track_data.get('Play Count'):
            play_count = ET.SubElement(entry, 'play-count')
            play_count.text = str(track_data['Play Count'])

        # Rating (convert from 0-100 to 0-5 stars)
        if track_data.get('Rating'):
            rating = ET.SubElement(entry, 'rating')
            rating.text = str(self.itunes_rating_to_stars(track_data['Rating']))

        self.stats['converted'] += 1
        return entry

    def convert(self, input_path: str, output_path: str, dry_run: bool = False) -> dict:
        """
        Convert iTunes library to Rhythmbox format.

        Args:
            input_path: Path to iTunes Music Library.xml
            output_path: Path for output rhythmdb.xml
            dry_run: If True, don't write output file

        Returns:
            Statistics dict with conversion results
        """
        print(f"Reading iTunes library from: {input_path}")

        # Parse iTunes plist
        try:
            with open(input_path, 'rb') as f:
                plist = plistlib.load(f)
        except Exception as e:
            print(f"Error reading iTunes library: {e}", file=sys.stderr)
            self.stats['errors'] += 1
            return self.stats

        tracks = plist.get('Tracks', {})
        self.stats['total'] = len(tracks)
        print(f"Found {self.stats['total']} tracks in iTunes library")

        # Create root element
        root = ET.Element('rhythmdb')
        root.set('version', '2.0')

        # Convert each track
        for track_id, track_data in tracks.items():
            entry = self.convert_track(track_id, track_data)
            if entry is not None:
                root.append(entry)

            # Progress indicator
            if self.stats['total'] > 100:
                processed = self.stats['converted'] + self.stats['skipped']
                if processed % 1000 == 0:
                    print(f"  Processed {processed}/{self.stats['total']} tracks...")

        # Generate XML
        tree = ET.ElementTree(root)

        if not dry_run:
            print(f"\nWriting Rhythmbox library to: {output_path}")

            # Pretty print
            xml_str = ET.tostring(root, encoding='unicode')
            dom = minidom.parseString(xml_str)
            pretty_xml = dom.toprettyxml(indent='  ')

            # Remove extra blank lines and fix XML declaration
            lines = [line for line in pretty_xml.split('\n') if line.strip()]
            # Replace XML declaration with standalone="yes"
            if lines and lines[0].startswith('<?xml'):
                lines[0] = '<?xml version="1.0" standalone="yes"?>'

            with open(output_path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines))

        # Print summary
        print("\n" + "=" * 50)
        print("Conversion Summary")
        print("=" * 50)
        print(f"Total tracks:     {self.stats['total']}")
        print(f"Converted:        {self.stats['converted']}")
        print(f"Skipped:          {self.stats['skipped']}")
        print(f"Errors:           {self.stats['errors']}")

        return self.stats


def main():
    parser = argparse.ArgumentParser(
        description='Convert iTunes Music Library.xml to Rhythmbox rhythmdb.xml format'
    )
    parser.add_argument(
        'input',
        help='Path to iTunes Music Library.xml'
    )
    parser.add_argument(
        '-o', '--output',
        help='Output path for rhythmdb.xml (default: ./rhythmdb.xml)',
        default='./rhythmdb.xml'
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Parse and show stats without writing output'
    )
    parser.add_argument(
        '--path-map',
        action='append',
        metavar='OLD=NEW',
        help='Path mapping (can be used multiple times). E.g., --path-map "C:/zion/=/home/user/zion/"'
    )

    args = parser.parse_args()

    # Parse path mappings
    path_mappings = {}
    if args.path_map:
        for mapping in args.path_map:
            if '=' in mapping:
                old, new = mapping.split('=', 1)
                path_mappings[old] = new

    # Default path mapping for common Windows to Linux conversion
    if not path_mappings:
        # Try to detect common mappings
        path_mappings = {
            'C:/zion/': '/home/jericho/zion/',
        }

    converter = iTunesToRhythmboxConverter(path_mappings=path_mappings)
    stats = converter.convert(args.input, args.output, dry_run=args.dry_run)

    return 0 if stats['errors'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
