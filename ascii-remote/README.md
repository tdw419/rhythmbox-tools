# ASCII Remote

Web-based remote control for Rhythmbox with an ASCII art interface. Real-time updates via WebSocket.

## Quick Start

```bash
cd ascii-remote
node server.js
# Open http://localhost:3840
```

Or use the desktop shortcut:
```bash
./install.sh
```

## API

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/state` | GET | Current player state |
| `/api/command` | POST | Send a command |

### Commands

```json
{ "cmd": "play-pause" }
{ "cmd": "next" }
{ "cmd": "prev" }
{ "cmd": "stop" }
{ "cmd": "vol-up" }
{ "cmd": "vol-down" }
{ "cmd": "shuffle" }
{ "cmd": "repeat" }
{ "cmd": "playlist", "arg": "Playlist Name" }
{ "cmd": "rate-N" }  // N = 1-5
```

## Screenshot

```
┌──────────────────────────────────────────────────────────────────┐
│              ♪  R H Y T H M B O X   R E M O T E  ♪              │
├──────────────────────────────────────────────────────────────────┤
│  ▶ You Are There - Worship                                    │
│  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░░░  3:09 / 5:32           │
│                                                                  │
│   [prev]    [play-pause]    [next]    [stop]                    │
│                                                                  │
│   Vol: ████████████ 100%   [vol-down] [vol-up]                  │
├──────────────────────┬───────────────────────────────────────────┤
│ PLAYLISTS            │ STATUS                                   │
├──────────────────────┼───────────────────────────────────────────┤
│ ►_Worship2           │ Now: Playing                             │
└──────────────────────┴───────────────────────────────────────────┘
```

## Requirements

- Node.js 18+
- Rhythmbox 3.x
- `ws` npm package (WebSocket)
