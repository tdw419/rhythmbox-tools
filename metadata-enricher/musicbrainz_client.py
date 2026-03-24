#!/usr/bin/env python3
"""
Music Metadata Client

Provides access to multiple music databases:
- iTunes Search API (primary - free, no auth, reliable)
- MusicBrainz API (secondary - more detailed, requires rate limiting)
- Discogs API (tertiary - good for release info)

iTunes Search API is used as primary because:
- Free with no authentication required
- Fast and reliable
- Good metadata quality
- No rate limiting for reasonable use
"""

import json
import time
import hashlib
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from pathlib import Path
from datetime import datetime, timedelta
import requests

from config import MusicBrainzConfig


@dataclass
class Recording:
    """Represents a music recording from any source."""
    mbid: str  # Unique ID (from iTunes, MusicBrainz, or generated)
    title: str
    artist: str
    artist_mbid: Optional[str] = None
    album: Optional[str] = None
    album_mbid: Optional[str] = None
    duration: Optional[int] = None  # milliseconds
    date: Optional[str] = None
    track_number: Optional[int] = None
    genres: List[str] = field(default_factory=list)
    score: int = 0  # Search relevance score (0-100)
    source: str = "unknown"  # 'itunes', 'musicbrainz', 'discogs'


@dataclass
class CacheEntry:
    """A cached API response."""
    timestamp: datetime
    data: Any


class MusicMetadataClient:
    """
    Client for multiple music metadata APIs.

    Uses iTunes Search API as primary (most reliable).
    Falls back to other sources when needed.
    """

    def __init__(self, config: Optional[MusicBrainzConfig] = None):
        self.config = config or MusicBrainzConfig()
        self._cache: Dict[str, CacheEntry] = {}
        self._cache_file: Optional[Path] = None
        self._last_request_time: float = 0.0

        # Initialize cache
        if self.config.cache_dir:
            self.config.cache_dir.mkdir(parents=True, exist_ok=True)
            self._cache_file = self.config.cache_dir / "metadata_cache.json"
            self._load_cache()

    def _load_cache(self) -> None:
        """Load cache from disk."""
        if not self._cache_file or not self._cache_file.exists():
            return

        try:
            with open(self._cache_file, 'r') as f:
                data = json.load(f)

            for key, entry in data.items():
                self._cache[key] = CacheEntry(
                    timestamp=datetime.fromisoformat(entry['timestamp']),
                    data=entry['data']
                )
        except Exception as e:
            print(f"Warning: Could not load cache: {e}")

    def _save_cache(self) -> None:
        """Save cache to disk."""
        if not self._cache_file:
            return

        try:
            data = {}
            for key, entry in self._cache.items():
                data[key] = {
                    'timestamp': entry.timestamp.isoformat(),
                    'data': entry.data
                }

            with open(self._cache_file, 'w') as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            print(f"Warning: Could not save cache: {e}")

    def _get_cache_key(self, source: str, query: str) -> str:
        """Generate cache key."""
        combined = f"{source}:{query}"
        return hashlib.sha256(combined.encode()).hexdigest()[:16]

    def _get_cached(self, cache_key: str) -> Optional[Any]:
        """Get cached response if still valid."""
        if cache_key not in self._cache:
            return None

        entry = self._cache[cache_key]
        age = datetime.now() - entry.timestamp

        if age > timedelta(days=self.config.cache_ttl_days):
            del self._cache[cache_key]
            return None

        return entry.data

    def _set_cache(self, cache_key: str, data: Any) -> None:
        """Cache a response."""
        self._cache[cache_key] = CacheEntry(
            timestamp=datetime.now(),
            data=data
        )
        self._save_cache()

    def _rate_limit(self) -> None:
        """Enforce rate limiting."""
        elapsed = time.time() - self._last_request_time
        min_interval = 1.0 / self.config.rate_limit_per_second

        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)

    def search_recordings(
        self,
        title: str,
        artist: Optional[str] = None,
        album: Optional[str] = None,
        duration: Optional[int] = None,
        limit: int = 10
    ) -> List[Recording]:
        """
        Search for recordings using iTunes Search API.

        Args:
            title: Song title
            artist: Artist name
            album: Album name
            duration: Duration in seconds (used for scoring, not search)
            limit: Maximum results

        Returns:
            List of Recording objects
        """
        # Build search query
        query_parts = [title]
        if artist:
            query_parts.append(artist)
        if album:
            query_parts.append(album)

        query = ' '.join(query_parts)

        # Check cache
        cache_key = self._get_cache_key('itunes', query)
        cached = self._get_cached(cache_key)
        if cached:
            return [self._dict_to_recording(r) for r in cached]

        # Rate limit
        self._rate_limit()

        # Search iTunes
        try:
            response = requests.get(
                'https://itunes.apple.com/search',
                params={
                    'term': query,
                    'media': 'music',
                    'entity': 'song',
                    'limit': limit * 2,  # Get more for filtering
                    'lang': 'en_us'
                },
                headers={'User-Agent': self.config.user_agent},
                timeout=self.config.timeout_seconds
            )

            self._last_request_time = time.time()

            if not response.ok:
                return []

            data = response.json()
            results = data.get('results', [])

            # Convert to Recordings
            recordings = []
            for item in results:
                rec = self._parse_itunes_result(item, duration)
                recordings.append(rec)

            # Sort by relevance score
            recordings.sort(key=lambda r: r.score, reverse=True)

            # Cache results
            self._set_cache(cache_key, [self._recording_to_dict(r) for r in recordings[:limit]])

            return recordings[:limit]

        except Exception as e:
            print(f"iTunes search error: {e}")
            return []

    def _parse_itunes_result(self, item: Dict, query_duration: Optional[int] = None) -> Recording:
        """Parse iTunes API result into Recording."""
        # Extract genres
        genres = []
        if item.get('primaryGenreName'):
            genres.append(item['primaryGenreName'])

        # Calculate score based on match quality
        score = 100

        # Duration bonus/penalty
        duration_ms = None
        if item.get('trackTimeMillis'):
            duration_ms = item['trackTimeMillis']
            if query_duration:
                diff = abs((duration_ms / 1000) - query_duration)
                if diff <= 5:
                    score += 10
                elif diff > 30:
                    score -= 20

        # Generate unique ID from iTunes track ID
        mbid = f"itunes:{item.get('trackId', hash(item.get('trackName', '')))}"

        return Recording(
            mbid=mbid,
            title=item.get('trackName', ''),
            artist=item.get('artistName', ''),
            artist_mbid=f"itunes:{item.get('artistId')}" if item.get('artistId') else None,
            album=item.get('collectionName'),
            album_mbid=f"itunes:{item.get('collectionId')}" if item.get('collectionId') else None,
            duration=duration_ms,
            date=item.get('releaseDate', '')[:10] if item.get('releaseDate') else None,
            track_number=item.get('trackNumber'),
            genres=genres,
            score=score,
            source='itunes'
        )

    def _recording_to_dict(self, rec: Recording) -> Dict:
        """Convert Recording to dict for caching."""
        return {
            'mbid': rec.mbid,
            'title': rec.title,
            'artist': rec.artist,
            'artist_mbid': rec.artist_mbid,
            'album': rec.album,
            'album_mbid': rec.album_mbid,
            'duration': rec.duration,
            'date': rec.date,
            'track_number': rec.track_number,
            'genres': rec.genres,
            'score': rec.score,
            'source': rec.source
        }

    def _dict_to_recording(self, d: Dict) -> Recording:
        """Convert dict back to Recording."""
        return Recording(**d)

    def get_recording(self, mbid: str) -> Optional[Recording]:
        """
        Get a specific recording by ID.

        For iTunes IDs, we need to do a lookup.
        """
        if mbid.startswith('itunes:'):
            track_id = mbid.split(':')[1]
            return self._lookup_itunes_track(track_id)
        return None

    def _lookup_itunes_track(self, track_id: str) -> Optional[Recording]:
        """Look up a track by iTunes ID."""
        try:
            response = requests.get(
                'https://itunes.apple.com/lookup',
                params={'id': track_id, 'entity': 'song'},
                headers={'User-Agent': self.config.user_agent},
                timeout=self.config.timeout_seconds
            )

            if response.ok:
                data = response.json()
                results = data.get('results', [])
                if results:
                    return self._parse_itunes_result(results[0])

        except Exception as e:
            print(f"iTunes lookup error: {e}")

        return None

    def clear_cache(self) -> None:
        """Clear the cache."""
        self._cache.clear()
        if self._cache_file and self._cache_file.exists():
            self._cache_file.unlink()


# Alias for backward compatibility
MusicBrainzClient = MusicMetadataClient


if __name__ == "__main__":
    from config import MusicBrainzConfig

    config = MusicBrainzConfig(contact="test@example.com")
    client = MusicMetadataClient(config)

    print("Testing iTunes Search API...")
    print(f"User-Agent: {config.user_agent}\n")

    # Test search
    print("Searching for 'Bohemian Rhapsody' by Queen...")
    results = client.search_recordings(
        title="Bohemian Rhapsody",
        artist="Queen",
        limit=5
    )

    for i, rec in enumerate(results, 1):
        print(f"\n{i}. {rec.title}")
        print(f"   Artist: {rec.artist}")
        print(f"   Album: {rec.album}")
        print(f"   Duration: {rec.duration}ms" if rec.duration else "")
        print(f"   Genre: {', '.join(rec.genres) if rec.genres else 'N/A'}")
        print(f"   Release: {rec.date}")
        print(f"   Track #: {rec.track_number}")
        print(f"   Score: {rec.score}")
        print(f"   Source: {rec.source}")
