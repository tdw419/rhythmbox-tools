# iTunes Import

Import iTunes library and playlists into Rhythmbox.

## Scripts

### `itunes_to_rhythmbox.py`

Converts iTunes XML library to Rhythmbox format:
- Imports all tracks with metadata
- Preserves ratings and play counts
- Creates Rhythmbox-compatible database entries

```bash
python3 itunes_to_rhythmbox.py /path/to/iTunes\ Library.xml
```

### `m3u8_to_rhythmbox_playlists.py`

Imports M3U8 playlists into Rhythmbox:
- Parses M3U8 format
- Creates Rhythmbox playlist entries
- Handles relative and absolute paths

```bash
python3 m3u8_to_rhythmbox_playlists.py /path/to/playlists/
```

## Requirements

- Python 3.8+
- Rhythmbox 3.x
