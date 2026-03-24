#!/usr/bin/env python3
"""Convert .m3u8 playlists to Rhythmbox playlists.xml format."""

import os
import sys
import glob
from urllib.parse import quote
from xml.dom import minidom
import xml.etree.ElementTree as ET


MUSIC_BASE = "/home/jericho/zion/data/Music"

# Path prefix mappings from m3u8 paths to Linux paths
PATH_MAPPINGS = [
    ("/storage/8132-16EE/Music/iTunes/", f"{MUSIC_BASE}/Music/"),
    ("Music\\", f"{MUSIC_BASE}/Music/"),
    ("Music/", f"{MUSIC_BASE}/Music/"),
]


def convert_path(m3u_path: str) -> str:
    """Convert m3u8 path to Linux path."""
    path = m3u_path.strip()
    
    for old, new in PATH_MAPPINGS:
        if path.startswith(old):
            path = new + path[len(old):]
            break
    
    # Normalize separators
    path = path.replace('\\', '/')
    return path


def path_to_uri(path: str) -> str:
    """Convert filesystem path to file:// URI with proper encoding."""
    parts = path.split('/')
    encoded = '/'.join(quote(p, safe='') for p in parts)
    return f"file://{encoded}"


def build_db_lookup() -> dict:
    """Build a lookup from filename to DB location URI."""
    from urllib.parse import unquote
    db_path = os.path.expanduser("~/.local/share/rhythmbox/rhythmdb.xml")
    lookup = {}  # filename -> list of full URIs
    
    if not os.path.exists(db_path):
        return lookup
    
    tree = ET.parse(db_path)
    for entry in tree.getroot():
        loc = entry.find('location')
        if loc is not None and loc.text:
            # Key by decoded filename
            decoded = unquote(loc.text)
            fname = decoded.split('/')[-1].lower()
            # Also key by artist/album/file path fragment
            parts = decoded.split('/')
            if len(parts) >= 3:
                # Use last 3 path components as a more specific key
                key3 = '/'.join(p.lower() for p in parts[-3:])
                lookup[key3] = loc.text
            if len(parts) >= 2:
                key2 = '/'.join(p.lower() for p in parts[-2:])
                if key2 not in lookup:
                    lookup[key2] = loc.text
            if fname not in lookup:
                lookup[fname] = loc.text
    
    return lookup


def parse_m3u8(filepath: str) -> list:
    """Parse m3u8 file, return list of file paths."""
    tracks = []
    try:
        # Try utf-8 first, fall back to latin-1
        for encoding in ['utf-8', 'utf-8-sig', 'latin-1']:
            try:
                with open(filepath, 'r', encoding=encoding) as f:
                    lines = f.readlines()
                break
            except UnicodeDecodeError:
                continue
        else:
            return tracks

        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            linux_path = convert_path(line)
            tracks.append(linux_path)
    except Exception as e:
        print(f"  Error reading {filepath}: {e}", file=sys.stderr)
    return tracks


def main():
    m3u_dir = MUSIC_BASE
    playlists_file = os.path.expanduser("~/.local/share/rhythmbox/playlists.xml")
    
    # Parse existing playlists.xml to preserve auto playlists
    existing_auto = []
    if os.path.exists(playlists_file):
        try:
            tree = ET.parse(playlists_file)
            root = tree.getroot()
            for pl in root:
                if pl.get('type') in ('automatic', 'queue'):
                    existing_auto.append(pl)
        except Exception as e:
            print(f"Warning: couldn't parse existing playlists.xml: {e}")
    
    # Find all m3u8 files
    m3u_files = sorted(glob.glob(os.path.join(m3u_dir, "*.m3u8")))
    print(f"Found {len(m3u_files)} .m3u8 playlists in {m3u_dir}")
    
    # Build new playlists.xml
    new_root = ET.Element('rhythmdb-playlists')
    
    # Build DB lookup for matching playlist tracks to database entries
    print("Building database lookup...")
    db_lookup = build_db_lookup()
    print(f"  {len(db_lookup)} entries in lookup table")
    
    total_tracks = 0
    matched_tracks = 0
    empty_playlists = 0
    
    for m3u_file in m3u_files:
        name = os.path.splitext(os.path.basename(m3u_file))[0]
        tracks = parse_m3u8(m3u_file)
        
        if not tracks:
            empty_playlists += 1
            print(f"  SKIP (empty): {name}")
            continue
        
        # Create static playlist
        pl = ET.SubElement(new_root, 'playlist')
        pl.set('name', name)
        pl.set('show-browser', 'true')
        pl.set('browser-position', '180')
        pl.set('search-type', 'search-match')
        pl.set('type', 'static')
        
        pl_matched = 0
        for track_path in tracks:
            total_tracks += 1
            
            # Try to find matching DB URI using path fragments
            parts = track_path.split('/')
            db_uri = None
            
            # Try last 3 components, then 2, then filename
            if len(parts) >= 3:
                key3 = '/'.join(p.lower() for p in parts[-3:])
                db_uri = db_lookup.get(key3)
            if not db_uri and len(parts) >= 2:
                key2 = '/'.join(p.lower() for p in parts[-2:])
                db_uri = db_lookup.get(key2)
            if not db_uri:
                fname = parts[-1].lower()
                db_uri = db_lookup.get(fname)
            
            if db_uri:
                loc = ET.SubElement(pl, 'location')
                loc.text = db_uri
                matched_tracks += 1
                pl_matched += 1
            # Skip tracks not in the DB - Rhythmbox will ignore them anyway
        
        if pl_matched > 0:
            print(f"  OK: {name} ({pl_matched}/{len(tracks)} matched in DB)")
        else:
            # Remove empty playlist
            new_root.remove(pl)
            empty_playlists += 1
            print(f"  SKIP (no DB matches): {name}")
    
    # Re-add existing auto playlists and queue
    for auto_pl in existing_auto:
        new_root.append(auto_pl)
    
    # Backup existing
    if os.path.exists(playlists_file):
        backup = playlists_file + '.bak'
        import shutil
        shutil.copy2(playlists_file, backup)
        print(f"\nBacked up existing playlists to {backup}")
    
    # Write
    xml_str = ET.tostring(new_root, encoding='unicode')
    dom = minidom.parseString(xml_str)
    pretty = dom.toprettyxml(indent='  ')
    # Fix declaration
    lines = [l for l in pretty.split('\n') if l.strip()]
    lines[0] = '<?xml version="1.0"?>'
    
    with open(playlists_file, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    
    print(f"\n{'='*50}")
    print(f"Playlist Import Summary")
    print(f"{'='*50}")
    print(f"Playlists imported: {len(m3u_files) - empty_playlists}")
    print(f"Empty/skipped:     {empty_playlists}")
    print(f"Total tracks:      {total_tracks}")
    print(f"Matched in DB:     {matched_tracks}")
    print(f"Not in DB:         {total_tracks - matched_tracks}")
    print(f"\nWritten to: {playlists_file}")


if __name__ == '__main__':
    main()
