#!/usr/bin/env python3
"""
Metadata Analyzer

Analyzes Rhythmbox database entries to identify missing or low-quality metadata.
Provides scoring and filtering capabilities.
"""

from dataclasses import dataclass
from typing import List, Optional, Set, Dict
from pathlib import Path
import re

from rhythmdb_parser import RhythmDBEntry


@dataclass
class MetadataScore:
    """Score for an entry's metadata quality."""
    entry: RhythmDBEntry
    completeness: float  # 0.0 - 1.0
    missing_fields: List[str]
    placeholder_fields: List[str]
    searchable: bool  # Has enough info to search?

    @property
    def needs_enrichment(self) -> bool:
        return len(self.missing_fields) > 0 or len(self.placeholder_fields) > 0


# Fields that are considered essential for identification
ESSENTIAL_FIELDS = {'title', 'artist', 'album'}

# Fields that can be enriched
ENRICHABLE_FIELDS = ['genre', 'artist', 'album', 'date', 'track_number']

# Placeholder values that indicate missing data
PLACEHOLDER_PATTERNS = {
    'genre': {'', 'default', 'unknown', 'Unknown', 'Other', 'none', 'N/A'},
    'artist': {'', 'unknown', 'Unknown', 'Various Artists', 'Various', 'Artist'},
    'album': {'', 'unknown', 'Unknown', 'Unknown Album', 'Single', 'none'},
    'date': {0, None},
    'track_number': {0, None},
}

# Patterns that suggest the title might contain metadata
TITLE_METADATA_PATTERNS = [
    r'^(?P<artist>.+?)\s*-\s*(?P<title>.+)$',  # "Artist - Title"
    r'^(?P<track>\d+)\s*[\.\-]\s*(?P<title>.+)$',  # "01. Title"
    r'^\[(?P<artist>.+?)\]\s*(?P<title>.+)$',  # "[Artist] Title"
]


class MetadataAnalyzer:
    """Analyzes metadata quality and identifies enrichment candidates."""

    def __init__(self, entries: List[RhythmDBEntry]):
        self.entries = entries
        self.scores: Dict[str, MetadataScore] = {}
        self._analyzed = False

    def analyze(self) -> Dict[str, MetadataScore]:
        """
        Analyze all entries and compute metadata scores.

        Returns:
            Dict mapping location to MetadataScore
        """
        self.scores.clear()

        for entry in self.entries:
            if entry.entry_type != 'song':
                continue

            score = self._score_entry(entry)
            self.scores[entry.location] = score

        self._analyzed = True
        return self.scores

    def _score_entry(self, entry: RhythmDBEntry) -> MetadataScore:
        """Score a single entry's metadata."""
        total_fields = len(ENRICHABLE_FIELDS) + 1  # +1 for title (always required)
        filled_fields = 0
        missing = []
        placeholders = []

        # Title is always required
        if entry.title and entry.title.strip():
            filled_fields += 1
        else:
            missing.append('title')

        # Check each enrichable field
        for field in ENRICHABLE_FIELDS:
            value = getattr(entry, field, None)

            if value is None or value == '':
                missing.append(field)
            elif self._is_placeholder(field, value):
                placeholders.append(field)
            else:
                filled_fields += 1

        # Calculate completeness
        completeness = filled_fields / total_fields

        # Check if searchable (needs at least title or artist)
        searchable = bool(entry.title and entry.title.strip())

        return MetadataScore(
            entry=entry,
            completeness=completeness,
            missing_fields=missing,
            placeholder_fields=placeholders,
            searchable=searchable
        )

    def _is_placeholder(self, field: str, value) -> bool:
        """Check if a value is a placeholder."""
        placeholders = PLACEHOLDER_PATTERNS.get(field, set())

        if isinstance(value, str):
            return value.strip() in placeholders
        elif isinstance(value, int):
            return value in placeholders
        return value in placeholders

    def get_entries_needing_enrichment(
        self,
        fields: Optional[List[str]] = None,
        min_completeness: float = 0.0,
        require_searchable: bool = True
    ) -> List[RhythmDBEntry]:
        """
        Get entries that need metadata enrichment.

        Args:
            fields: Specific fields to check. None = any field.
            min_completeness: Minimum completeness score (exclusive)
            require_searchable: Only include entries with enough info to search

        Returns:
            List of entries needing enrichment
        """
        if not self._analyzed:
            self.analyze()

        results = []

        for score in self.scores.values():
            if not score.needs_enrichment:
                continue

            if require_searchable and not score.searchable:
                continue

            if score.completeness <= min_completeness:
                continue

            if fields:
                # Check if any of the specified fields need enrichment
                needs_fields = set(score.missing_fields + score.placeholder_fields)
                if not needs_fields.intersection(fields):
                    continue

            results.append(score.entry)

        return results

    def get_stats(self) -> Dict:
        """Get analysis statistics."""
        if not self._analyzed:
            self.analyze()

        total = len(self.scores)
        if total == 0:
            return {'total': 0}

        needs_enrichment = sum(1 for s in self.scores.values() if s.needs_enrichment)
        searchable = sum(1 for s in self.scores.values() if s.searchable)

        # Count by field
        field_counts = {f: 0 for f in ENRICHABLE_FIELDS}
        for score in self.scores.values():
            for field in score.missing_fields + score.placeholder_fields:
                if field in field_counts:
                    field_counts[field] += 1

        # Completeness distribution
        bins = {'0-25%': 0, '25-50%': 0, '50-75%': 0, '75-99%': 0, '100%': 0}
        for score in self.scores.values():
            pct = score.completeness * 100
            if pct < 25:
                bins['0-25%'] += 1
            elif pct < 50:
                bins['25-50%'] += 1
            elif pct < 75:
                bins['50-75%'] += 1
            elif pct < 100:
                bins['75-99%'] += 1
            else:
                bins['100%'] += 1

        return {
            'total': total,
            'needs_enrichment': needs_enrichment,
            'searchable': searchable,
            'pct_complete': (total - needs_enrichment) / total * 100,
            'field_gaps': field_counts,
            'completeness_distribution': bins,
        }

    def extract_metadata_from_title(self, entry: RhythmDBEntry) -> Optional[Dict[str, str]]:
        """
        Try to extract artist/title from the entry's title field.

        Returns:
            Dict with extracted fields, or None if no pattern matched
        """
        if not entry.title:
            return None

        for pattern in TITLE_METADATA_PATTERNS:
            match = re.match(pattern, entry.title.strip())
            if match:
                return match.groupdict()

        return None

    def get_search_terms(self, entry: RhythmDBEntry) -> Dict[str, str]:
        """
        Get the best search terms for an entry.

        Uses title, artist, and filename as fallbacks.
        """
        terms = {
            'title': None,
            'artist': None,
            'album': None,
            'duration': entry.duration,
        }

        # Try to extract from title if artist is missing
        if not entry.artist or self._is_placeholder('artist', entry.artist):
            extracted = self.extract_metadata_from_title(entry)
            if extracted:
                terms['title'] = extracted.get('title', entry.title)
                terms['artist'] = extracted.get('artist')
            else:
                terms['title'] = entry.title
        else:
            terms['title'] = entry.title
            terms['artist'] = entry.artist

        # Use album if not a placeholder
        if entry.album and not self._is_placeholder('album', entry.album):
            terms['album'] = entry.album

        # Clean up None values
        terms = {k: v for k, v in terms.items() if v}

        return terms


if __name__ == "__main__":
    from rhythmdb_parser import RhythmDBParser

    db_path = Path.home() / ".local/share/rhythmbox/rhythmdb.xml"
    print(f"Parsing {db_path}...")

    parser = RhythmDBParser(str(db_path))
    parser.parse()

    print(f"Analyzing {len(parser.entries)} entries...")
    analyzer = MetadataAnalyzer(parser.get_entries())
    stats = analyzer.get_stats()

    print("\nMetadata Analysis:")
    print(f"  Total entries: {stats['total']}")
    print(f"  Needs enrichment: {stats['needs_enrichment']} ({stats['pct_complete']:.1f}% complete)")
    print(f"  Searchable: {stats['searchable']}")

    print("\nField Gaps:")
    for field, count in stats['field_gaps'].items():
        print(f"  {field}: {count}")

    print("\nCompleteness Distribution:")
    for bin_name, count in stats['completeness_distribution'].items():
        pct = count / stats['total'] * 100
        bar = '█' * int(pct / 2)
        print(f"  {bin_name}: {count:5d} {bar}")

    # Show sample entries needing enrichment
    print("\nSample entries needing enrichment:")
    needs = analyzer.get_entries_needing_enrichment()[:5]
    for entry in needs:
        score = analyzer.scores[entry.location]
        print(f"\n  Title: {entry.title}")
        print(f"    Artist: {entry.artist or '(missing)'}")
        print(f"    Album: {entry.album or '(missing)'}")
        print(f"    Genre: {entry.genre or '(missing)'}")
        print(f"    Missing: {', '.join(score.missing_fields + score.placeholder_fields)}")
        print(f"    Search terms: {analyzer.get_search_terms(entry)}")
