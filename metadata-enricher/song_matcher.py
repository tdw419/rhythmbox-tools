#!/usr/bin/env python3
"""
Song Matcher

Matches local library entries to MusicBrainz recordings using
fuzzy string matching and duration comparison.
"""

from dataclasses import dataclass
from typing import Optional, List, Dict, Tuple
import re
from difflib import SequenceMatcher

from rhythmdb_parser import RhythmDBEntry
from musicbrainz_client import Recording, MusicBrainzClient
from metadata_analyzer import MetadataAnalyzer
from config import MatchingConfig


@dataclass
class MatchResult:
    """Result of matching an entry to a recording."""
    entry: RhythmDBEntry
    recording: Recording
    confidence: float  # 0.0 - 1.0
    scores: Dict[str, float]  # Individual component scores
    matched_fields: List[str]

    @property
    def is_high_confidence(self) -> bool:
        return self.confidence >= 0.8

    @property
    def needs_review(self) -> bool:
        return 0.6 <= self.confidence < 0.8


class SongMatcher:
    """
    Matches local songs to MusicBrainz recordings.

    Uses a weighted scoring system combining:
    - Title similarity (fuzzy match)
    - Artist similarity (fuzzy match)
    - Album similarity (fuzzy match)
    - Duration match (exact within tolerance)
    """

    def __init__(
        self,
        client: MusicBrainzClient,
        config: Optional[MatchingConfig] = None
    ):
        self.client = client
        self.config = config or MatchingConfig()
        self.analyzer = MetadataAnalyzer([])

    def match(
        self,
        entry: RhythmDBEntry,
        max_results: int = 5
    ) -> List[MatchResult]:
        """
        Find best matching recordings for an entry.

        Args:
            entry: Library entry to match
            max_results: Maximum number of matches to return

        Returns:
            List of MatchResult sorted by confidence (best first)
        """
        # Get search terms from entry
        search_terms = self._get_search_terms(entry)

        if not search_terms.get('title'):
            return []

        # Search MusicBrainz
        recordings = self.client.search_recordings(
            title=search_terms.get('title', ''),
            artist=search_terms.get('artist'),
            album=search_terms.get('album'),
            duration=search_terms.get('duration'),
            limit=20  # Get more to filter down
        )

        if not recordings:
            return []

        # Score each recording
        results = []
        for recording in recordings:
            result = self._score_match(entry, recording)
            if result and result.confidence >= self.config.min_confidence_review / 100:
                results.append(result)

        # Sort by confidence, limit results
        results.sort(key=lambda r: r.confidence, reverse=True)

        return results[:max_results]

    def _get_search_terms(self, entry: RhythmDBEntry) -> Dict[str, any]:
        """Extract search terms from entry."""
        terms = {
            'title': entry.title,
            'artist': None,
            'album': None,
            'duration': entry.duration,
        }

        # Clean up artist if not a placeholder
        if entry.artist and not self._is_placeholder('artist', entry.artist):
            # Remove featuring artists for better matching
            artist = re.sub(r'\s+[Ff](ea)?t\.?\s+.*', '', entry.artist)
            terms['artist'] = artist.strip()

        # Clean up album if not a placeholder
        if entry.album and not self._is_placeholder('album', entry.album):
            terms['album'] = entry.album.strip()

        # Try to extract from title if artist is missing
        if not terms['artist'] and entry.title:
            extracted = self.analyzer.extract_metadata_from_title(entry)
            if extracted:
                if extracted.get('artist'):
                    terms['artist'] = extracted['artist'].strip()
                if extracted.get('title'):
                    terms['title'] = extracted['title'].strip()

        return terms

    def _is_placeholder(self, field: str, value: str) -> bool:
        """Check if value is a placeholder."""
        placeholders = {
            'artist': {'', 'unknown', 'Unknown', 'Various Artists', 'Various'},
            'album': {'', 'unknown', 'Unknown', 'Unknown Album'},
        }
        return value.strip() in placeholders.get(field, set())

    def _score_match(
        self,
        entry: RhythmDBEntry,
        recording: Recording
    ) -> Optional[MatchResult]:
        """
        Score the match between an entry and recording.

        Returns None if match is too poor to consider.
        """
        scores = {}
        matched_fields = []

        # Title similarity (most important)
        title_score = self._string_similarity(entry.title, recording.title)
        scores['title'] = title_score
        if title_score > 0.7:
            matched_fields.append('title')

        # Artist similarity
        artist_score = 0.0
        if entry.artist and recording.artist:
            artist_score = self._string_similarity(entry.artist, recording.artist)
        elif not entry.artist and recording.artist:
            # Entry has no artist but recording does - partial credit
            artist_score = 0.5
        scores['artist'] = artist_score
        if artist_score > 0.7:
            matched_fields.append('artist')

        # Album similarity
        album_score = 0.0
        if entry.album and recording.album:
            album_score = self._string_similarity(entry.album, recording.album)
            if album_score > 0.7:
                matched_fields.append('album')
        scores['album'] = album_score

        # Duration match
        duration_score = 0.0
        if entry.duration and recording.duration:
            duration_score = self._duration_similarity(
                entry.duration,
                recording.duration / 1000  # Convert ms to seconds
            )
            if duration_score > 0.8:
                matched_fields.append('duration')
        scores['duration'] = duration_score

        # Calculate weighted confidence
        confidence = (
            scores['title'] * self.config.weight_title +
            scores['artist'] * self.config.weight_artist +
            scores['album'] * self.config.weight_album +
            scores['duration'] * self.config.weight_duration
        )

        # Bonus for exact title match
        if title_score > 0.95:
            confidence = min(1.0, confidence * 1.1)

        # Penalty if title is very poor
        if title_score < 0.4:
            confidence *= 0.5

        return MatchResult(
            entry=entry,
            recording=recording,
            confidence=confidence,
            scores=scores,
            matched_fields=matched_fields
        )

    def _string_similarity(self, s1: str, s2: str) -> float:
        """
        Calculate similarity between two strings.

        Uses fuzzy matching that handles:
        - Case differences
        - Punctuation differences
        - Partial matches
        """
        if not s1 or not s2:
            return 0.0

        # Normalize strings
        def normalize(s: str) -> str:
            s = s.lower().strip()
            # Remove common prefixes/suffixes
            s = re.sub(r'^the\s+', '', s)
            s = re.sub(r'\s*\([^)]*\)\s*$', '', s)  # Remove (feat. X) etc.
            s = re.sub(r'\s*-\s*remix\s*$', '', s, flags=re.I)
            s = re.sub(r'\s+', ' ', s)
            return s

        n1 = normalize(s1)
        n2 = normalize(s2)

        # Exact match
        if n1 == n2:
            return 1.0

        # Check if one contains the other
        if n1 in n2 or n2 in n1:
            shorter = min(len(n1), len(n2))
            longer = max(len(n1), len(n2))
            return shorter / longer

        # Fuzzy match using SequenceMatcher
        ratio = SequenceMatcher(None, n1, n2).ratio()

        # Also check word overlap
        words1 = set(n1.split())
        words2 = set(n2.split())
        if words1 and words2:
            word_overlap = len(words1 & words2) / max(len(words1), len(words2))
            ratio = max(ratio, word_overlap)

        return ratio

    def _duration_similarity(self, dur1: int, dur2: int) -> float:
        """
        Calculate duration similarity.

        Returns 1.0 for exact match, decreasing with difference.
        """
        if dur1 <= 0 or dur2 <= 0:
            return 0.0

        tolerance = self.config.duration_tolerance
        diff = abs(dur1 - dur2)

        if diff == 0:
            return 1.0
        elif diff <= tolerance:
            # Linear decrease within tolerance
            return 1.0 - (diff / tolerance) * 0.3
        else:
            # Exponential decrease beyond tolerance
            return max(0.0, 0.7 * (0.9 ** (diff - tolerance)))


def format_match_report(result: MatchResult) -> str:
    """Format a match result for display."""
    lines = [
        f"Title: {result.recording.title} (score: {result.scores['title']:.2f})",
        f"Artist: {result.recording.artist} (score: {result.scores['artist']:.2f})",
    ]

    if result.recording.album:
        lines.append(f"Album: {result.recording.album} (score: {result.scores['album']:.2f})")

    if result.recording.duration:
        dur_sec = result.recording.duration / 1000
        lines.append(f"Duration: {int(dur_sec // 60)}:{int(dur_sec % 60):02d} (score: {result.scores['duration']:.2f})")

    lines.append(f"Genres: {', '.join(result.recording.genres) or 'N/A'}")
    lines.append(f"Overall Confidence: {result.confidence:.2%}")

    return '\n'.join(lines)


if __name__ == "__main__":
    from config import MusicBrainzConfig, AppConfig
    from rhythmdb_parser import RhythmDBParser

    # Load config
    app_config = AppConfig()
    app_config.musicbrainz.contact = "test@example.com"

    # Initialize client and matcher
    client = MusicBrainzClient(app_config.musicbrainz)
    matcher = SongMatcher(client, app_config.matching)

    # Load database
    parser = RhythmDBParser(str(app_config.db_path))
    parser.parse()

    # Get entries needing enrichment
    from metadata_analyzer import MetadataAnalyzer
    analyzer = MetadataAnalyzer(parser.get_entries())
    needs = analyzer.get_entries_needing_enrichment(fields=['genre', 'artist'])[:5]

    print(f"Testing matching on {len(needs)} entries...\n")

    for entry in needs:
        print(f"Matching: {entry.title} by {entry.artist or 'Unknown'}")
        print(f"Duration: {entry.duration}s")
        print("-" * 50)

        results = matcher.match(entry, max_results=3)

        if results:
            for i, result in enumerate(results, 1):
                print(f"\nMatch {i} {'[HIGH]' if result.is_high_confidence else '[REVIEW]' if result.needs_review else '[LOW]'}")
                print(format_match_report(result))
        else:
            print("No matches found")

        print("\n" + "=" * 60 + "\n")
