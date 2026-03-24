#!/usr/bin/env python3
"""
Rhythmbox Database Parser

Parses and writes Rhythmbox rhythmdb.xml format.
Preserves all existing data while allowing selective field updates.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Dict, List, Iterator
from urllib.parse import unquote
import hashlib
import tempfile
import shutil


@dataclass
class RhythmDBEntry:
    """Represents a single entry in the Rhythmbox database."""
    location: str
    entry_type: str = "song"
    title: str = ""
    artist: Optional[str] = None
    album: Optional[str] = None
    genre: Optional[str] = None
    track_number: Optional[int] = None
    duration: Optional[int] = None  # seconds
    file_size: Optional[int] = None
    date: Optional[int] = None  # Julian day or year
    bitrate: Optional[int] = None
    media_type: Optional[str] = None
    mtime: Optional[int] = None
    first_seen: Optional[int] = None
    last_seen: Optional[int] = None
    rating: Optional[int] = None  # 0-5
    play_count: Optional[int] = None
    last_played: Optional[int] = None
    # Store any unknown elements for preservation
    extra_elements: Dict[str, str] = field(default_factory=dict)

    @property
    def filename(self) -> str:
        """Extract filename from location URI."""
        if self.location.startswith("file://"):
            return unquote(self.location[7:])
        return self.location

    @property
    def basename(self) -> str:
        """Get just the filename without path."""
        return Path(self.filename).name

    def get_field(self, field_name: str) -> Optional[str]:
        """Get a field value by name."""
        return getattr(self, field_name, None)

    def set_field(self, field_name: str, value: Optional[str]) -> bool:
        """Set a field value by name. Returns True if changed."""
        current = getattr(self, field_name, None)
        if current == value:
            return False
        setattr(self, field_name, value)
        return True


# Map XML element names to RhythmDBEntry fields
ELEMENT_MAP = {
    'title': ('title', str),
    'artist': ('artist', str),
    'album': ('album', str),
    'genre': ('genre', str),
    'track-number': ('track_number', int),
    'duration': ('duration', int),
    'file-size': ('file_size', int),
    'date': ('date', int),
    'bitrate': ('bitrate', int),
    'media-type': ('media_type', str),
    'mtime': ('mtime', int),
    'first-seen': ('first_seen', int),
    'last-seen': ('last_seen', int),
    'rating': ('rating', int),
    'play-count': ('play_count', int),
    'last-played': ('last_played', int),
}

# Fields that should be written as empty if None
EMPTY_FIELDS = {'artist', 'album', 'genre'}


class RhythmDBParser:
    """Parser for Rhythmbox rhythmdb.xml files."""

    def __init__(self, db_path: str):
        self.db_path = Path(db_path)
        self.entries: Dict[str, RhythmDBEntry] = {}
        self.version: str = "2.0"
        self._tree: Optional[ET.ElementTree] = None

    def parse(self) -> int:
        """
        Parse the database file.

        Returns:
            Number of entries parsed
        """
        self._tree = ET.parse(self.db_path)
        root = self._tree.getroot()

        if root.tag != 'rhythmdb':
            raise ValueError(f"Expected 'rhythmdb' root element, got '{root.tag}'")

        self.version = root.get('version', '2.0')
        self.entries.clear()

        for entry_elem in root.findall('entry'):
            entry = self._parse_entry(entry_elem)
            if entry and entry.location:
                self.entries[entry.location] = entry

        return len(self.entries)

    def _parse_entry(self, elem: ET.Element) -> Optional[RhythmDBEntry]:
        """Parse a single entry element."""
        entry_type = elem.get('type', 'song')
        entry = RhythmDBEntry(location="", entry_type=entry_type)

        known_elements = set(ELEMENT_MAP.keys())

        for child in elem:
            tag = child.tag
            text = child.text or ""

            if tag in ELEMENT_MAP:
                field_name, converter = ELEMENT_MAP[tag]
                try:
                    value = converter(text) if text else None
                    setattr(entry, field_name, value)
                except (ValueError, TypeError):
                    setattr(entry, field_name, text if text else None)
            elif tag == 'location':
                entry.location = text
            else:
                # Store unknown elements for preservation
                entry.extra_elements[tag] = text

        return entry if entry.location else None

    def get_entries(self) -> List[RhythmDBEntry]:
        """Get all entries as a list."""
        return list(self.entries.values())

    def get_entry(self, location: str) -> Optional[RhythmDBEntry]:
        """Get a specific entry by location."""
        return self.entries.get(location)

    def update_entry(self, entry: RhythmDBEntry) -> None:
        """Update or add an entry."""
        self.entries[entry.location] = entry

    def write(self, output_path: Optional[str] = None) -> str:
        """
        Write the database to a file.

        Args:
            output_path: Path to write to. If None, overwrites original.

        Returns:
            Path to the written file
        """
        output = Path(output_path) if output_path else self.db_path

        # Build new XML tree
        root = ET.Element('rhythmdb', version=self.version)

        for entry in self.entries.values():
            entry_elem = ET.SubElement(root, 'entry', type=entry.entry_type)
            self._build_entry_xml(entry, entry_elem)

        # Write atomically (write to temp, then rename)
        tree = ET.ElementTree(root)
        ET.indent(tree, space="  ")

        with tempfile.NamedTemporaryFile(
            mode='wb',
            dir=output.parent,
            delete=False,
            suffix='.xml'
        ) as f:
            temp_path = Path(f.name)
            tree.write(f, encoding='utf-8', xml_declaration=True)

        # Atomic rename
        shutil.move(str(temp_path), str(output))

        return str(output)

    def _build_entry_xml(self, entry: RhythmDBEntry, elem: ET.Element) -> None:
        """Build XML elements for an entry."""
        # Location first
        ET.SubElement(elem, 'location').text = entry.location

        # Standard fields in typical order
        field_order = [
            ('title', 'title'),
            ('genre', 'genre'),
            ('artist', 'artist'),
            ('album', 'album'),
            ('track-number', 'track_number'),
            ('duration', 'duration'),
            ('file-size', 'file_size'),
            ('mtime', 'mtime'),
            ('first-seen', 'first_seen'),
            ('last-seen', 'last_seen'),
            ('bitrate', 'bitrate'),
            ('date', 'date'),
            ('media-type', 'media_type'),
            ('rating', 'rating'),
            ('play-count', 'play_count'),
            ('last-played', 'last_played'),
        ]

        for xml_tag, attr_name in field_order:
            value = getattr(entry, attr_name, None)

            if value is not None:
                ET.SubElement(elem, xml_tag).text = str(value)
            elif attr_name in EMPTY_FIELDS:
                # Write empty element for these fields
                ET.SubElement(elem, xml_tag).text = ""

        # Preserve unknown elements
        for tag, text in entry.extra_elements.items():
            ET.SubElement(elem, tag).text = text

    def find_missing_metadata(
        self,
        fields: Optional[List[str]] = None
    ) -> Dict[str, List[RhythmDBEntry]]:
        """
        Find entries with missing or placeholder metadata.

        Args:
            fields: Fields to check. Default: ['genre', 'artist', 'album', 'date']

        Returns:
            Dict mapping field name to list of entries missing that field
        """
        if fields is None:
            fields = ['genre', 'artist', 'album', 'date']

        placeholder_values = {
            'genre': {'', 'default', 'unknown', 'Unknown'},
            'artist': {'', 'unknown', 'Unknown', 'Various Artists'},
            'album': {'', 'unknown', 'Unknown', 'Unknown Album'},
            'date': {0, None},
        }

        missing = {f: [] for f in fields}

        for entry in self.entries.values():
            if entry.entry_type != 'song':
                continue

            for field_name in fields:
                value = getattr(entry, field_name, None)
                placeholders = placeholder_values.get(field_name, {'', None})

                # Check for missing or placeholder values
                if value is None or value in placeholders:
                    missing[field_name].append(entry)
                elif field_name == 'date' and value == 0:
                    missing[field_name].append(entry)

        return missing

    def get_stats(self) -> Dict[str, int]:
        """Get database statistics."""
        missing = self.find_missing_metadata()

        return {
            'total_entries': len(self.entries),
            'songs': sum(1 for e in self.entries.values() if e.entry_type == 'song'),
            'missing_genre': len(missing['genre']),
            'missing_artist': len(missing['artist']),
            'missing_album': len(missing['album']),
            'missing_date': len(missing['date']),
        }


def compute_checksum(file_path: Path) -> str:
    """Compute SHA256 checksum of a file."""
    sha256 = hashlib.sha256()
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            sha256.update(chunk)
    return sha256.hexdigest()


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        db_path = Path.home() / ".local/share/rhythmbox/rhythmdb.xml"
    else:
        db_path = Path(sys.argv[1])

    print(f"Parsing {db_path}...")
    parser = RhythmDBParser(str(db_path))
    count = parser.parse()

    print(f"Parsed {count} entries")
    print("\nStatistics:")
    for key, value in parser.get_stats().items():
        print(f"  {key}: {value}")
