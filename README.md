# Rhythmbox Tools

A collection of utilities for managing and controlling Rhythmbox music player on Linux.

## Contents

### `itunes-import/`

Import your iTunes library to Rhythmbox:
- Convert iTunes XML library to Rhythmbox format
- Import M3U8 playlists
- Preserve ratings, play counts, and metadata

```bash
cd itunes-import
python3 itunes_to_rhythmbox.py --help
```

### `ascii-remote/`

AI-powered web remote control with ASCII aesthetic:
- Real-time track info and progress
- Transport controls (play/pause/next/prev/stop)
- Volume control
- Playlist switching
- Shuffle/repeat toggles
- Star ratings

```bash
cd ascii-remote
node server.js
# Open http://localhost:3840
```

### `metadata-enricher/`

Enrich missing metadata using iTunes Search API:
- Fills in missing genre, artist, album, date
- Automatic backup before changes
- Confidence-based matching
- Dry-run mode for preview
- Interactive review mode

```bash
cd metadata-enricher

# Preview changes (dry run)
python3 rhythmdb_enrich.py --dry-run

# Apply high-confidence changes
python3 rhythmdb_enrich.py --min-confidence 90

# Interactive review
python3 rhythmdb_enrich.py --review
```

## Requirements

- Rhythmbox 3.x
- Python 3.8+ (for import tools and metadata enricher)
- Node.js 18+ (for ascii-remote)

## Installation

```bash
git clone https://github.com/tdw419/rhythmbox-tools.git
cd rhythmbox-tools
```

## License

MIT
