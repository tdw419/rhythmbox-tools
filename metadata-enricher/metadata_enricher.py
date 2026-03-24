#!/usr/bin/env python3
"""
Metadata Enricher

Orchestrates the metadata enrichment workflow:
1. Load database
2. Identify entries needing enrichment
3. Query music databases for metadata
4. Apply changes with confidence thresholds
5. Generate change reports
"""

from dataclasses import dataclass, field
from typing import Optional, List, Dict, Set, Callable
from pathlib import Path
from datetime import datetime
import json

from rhythmdb_parser import RhythmDBParser, RhythmDBEntry
from musicbrainz_client import MusicMetadataClient
from song_matcher import SongMatcher, MatchResult
from metadata_analyzer import MetadataAnalyzer
from config import AppConfig, MatchingConfig, GENRE_MAPPINGS


@dataclass
class Change:
    """Represents a proposed or applied change."""
    entry_location: str
    field: str
    old_value: Optional[str]
    new_value: str
    confidence: float
    source: str
    source_id: str

    def to_dict(self) -> Dict:
        return {
            'entry_location': self.entry_location,
            'field': self.field,
            'old_value': self.old_value,
            'new_value': self.new_value,
            'confidence': self.confidence,
            'source': self.source,
            'source_id': self.source_id
        }


@dataclass
class EnrichmentResult:
    """Result of enriching an entry."""
    entry: RhythmDBEntry
    match_result: Optional[MatchResult]
    changes: List[Change] = field(default_factory=list)
    skipped: bool = False
    skip_reason: str = ""
    processing_time_ms: int = 0

    @property
    def enriched(self) -> bool:
        return len(self.changes) > 0


class MetadataEnricher:
    """
    Orchestrates metadata enrichment for a Rhythmbox database.
    """

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig()
        self.client = MusicMetadataClient(self.config.musicbrainz)
        self.matcher = SongMatcher(self.client, self.config.matching)
        self.parser: Optional[RhythmDBParser] = None
        self.analyzer: Optional[MetadataAnalyzer] = None
        self.changes: List[Change] = []
        self.results: List[EnrichmentResult] = []

    def load_database(self, db_path: Optional[str] = None) -> int:
        """
        Load the Rhythmbox database.

        Returns:
            Number of entries loaded
        """
        path = db_path or str(self.config.db_path)
        self.parser = RhythmDBParser(path)
        count = self.parser.parse()

        self.analyzer = MetadataAnalyzer(self.parser.get_entries())
        self.analyzer.analyze()

        return count

    def get_entries_to_enrich(
        self,
        fields: Optional[List[str]] = None,
        max_entries: int = 0
    ) -> List[RhythmDBEntry]:
        """
        Get entries that need enrichment.

        Args:
            fields: Specific fields to check for gaps
            max_entries: Maximum entries to return (0 = unlimited)

        Returns:
            List of entries needing enrichment
        """
        if not self.analyzer:
            raise RuntimeError("Database not loaded. Call load_database() first.")

        entries = self.analyzer.get_entries_needing_enrichment(
            fields=fields or self.config.enrichment.fields,
            require_searchable=True
        )

        if max_entries > 0:
            entries = entries[:max_entries]

        return entries

    def enrich_entry(
        self,
        entry: RhythmDBEntry,
        fields: Optional[List[str]] = None,
        min_confidence: Optional[float] = None
    ) -> EnrichmentResult:
        """
        Enrich a single entry.

        Args:
            entry: Entry to enrich
            fields: Fields to enrich (None = all enrichable)
            min_confidence: Minimum confidence to apply changes

        Returns:
            EnrichmentResult with changes
        """
        import time
        start = time.time()

        result = EnrichmentResult(entry=entry, match_result=None)

        fields_to_enrich = fields or self.config.enrichment.fields
        threshold = min_confidence or (self.config.matching.min_confidence_auto / 100)

        # Find matches
        matches = self.matcher.match(entry, max_results=3)

        if not matches:
            result.skipped = True
            result.skip_reason = "No matches found"
            result.processing_time_ms = int((time.time() - start) * 1000)
            return result

        # Use best match
        best_match = matches[0]
        result.match_result = best_match

        if best_match.confidence < threshold:
            result.skipped = True
            result.skip_reason = f"Confidence {best_match.confidence:.1%} below threshold {threshold:.1%}"
            result.processing_time_ms = int((time.time() - start) * 1000)
            return result

        # Apply changes for each field
        recording = best_match.recording

        for field_name in fields_to_enrich:
            # Skip if preserve_existing and field already has value
            if self.config.enrichment.preserve_existing:
                current_value = getattr(entry, field_name, None)
                if current_value and not self._is_placeholder(field_name, current_value):
                    continue

            # Get new value from match
            new_value = self._get_field_from_recording(recording, field_name)

            if new_value:
                old_value = getattr(entry, field_name, None)
                change = Change(
                    entry_location=entry.location,
                    field=field_name,
                    old_value=str(old_value) if old_value else None,
                    new_value=str(new_value),
                    confidence=best_match.confidence,
                    source=recording.source,
                    source_id=recording.mbid
                )
                result.changes.append(change)

        result.processing_time_ms = int((time.time() - start) * 1000)
        return result

    def _is_placeholder(self, field: str, value) -> bool:
        """Check if a value is a placeholder that should be replaced."""
        from metadata_analyzer import PLACEHOLDER_PATTERNS
        placeholders = PLACEHOLDER_PATTERNS.get(field, set())
        if isinstance(value, str):
            return value.strip() in placeholders
        return value in placeholders

    def _get_field_from_recording(self, recording, field_name: str):
        """Get a field value from the recording."""
        if field_name == 'genre':
            if recording.genres:
                genre = recording.genres[0]
                # Map to normalized genre
                return GENRE_MAPPINGS.get(genre.lower(), genre)
            return None
        elif field_name == 'artist':
            return recording.artist
        elif field_name == 'album':
            return recording.album
        elif field_name == 'date':
            if recording.date:
                # Extract year
                return int(recording.date[:4])
            return None
        elif field_name == 'track_number':
            return recording.track_number
        return None

    def enrich_batch(
        self,
        entries: Optional[List[RhythmDBEntry]] = None,
        fields: Optional[List[str]] = None,
        progress_callback: Optional[Callable[[int, int, EnrichmentResult], None]] = None
    ) -> List[EnrichmentResult]:
        """
        Enrich a batch of entries.

        Args:
            entries: Entries to enrich (None = all needing enrichment)
            fields: Fields to enrich
            progress_callback: Called with (current, total, result)

        Returns:
            List of EnrichmentResult
        """
        if entries is None:
            entries = self.get_entries_to_enrich(
                fields=fields,
                max_entries=self.config.enrichment.max_entries
            )

        results = []
        total = len(entries)

        for i, entry in enumerate(entries):
            result = self.enrich_entry(entry, fields)
            results.append(result)
            self.results.append(result)

            if result.enriched:
                self.changes.extend(result.changes)

            if progress_callback:
                progress_callback(i + 1, total, result)

        return results

    def apply_changes(
        self,
        changes: Optional[List[Change]] = None,
        output_path: Optional[str] = None
    ) -> int:
        """
        Apply changes to the database.

        Args:
            changes: Changes to apply (None = all collected changes)
            output_path: Where to write (None = in-place)

        Returns:
            Number of changes applied
        """
        if not self.parser:
            raise RuntimeError("Database not loaded")

        changes_to_apply = changes or self.changes
        applied = 0

        for change in changes_to_apply:
            entry = self.parser.get_entry(change.entry_location)
            if entry:
                # Convert new_value to appropriate type
                field_name = change.field
                new_value = change.new_value

                if field_name in ('date', 'track_number', 'duration'):
                    try:
                        new_value = int(new_value)
                    except (ValueError, TypeError):
                        continue

                setattr(entry, field_name, new_value)
                self.parser.update_entry(entry)
                applied += 1

        # Write updated database
        self.parser.write(output_path)

        return applied

    def get_change_report(self) -> Dict:
        """Generate a summary report of all changes."""
        if not self.results:
            return {'total': 0}

        report = {
            'total_entries_processed': len(self.results),
            'entries_enriched': sum(1 for r in self.results if r.enriched),
            'entries_skipped': sum(1 for r in self.results if r.skipped),
            'total_changes': len(self.changes),
            'changes_by_field': {},
            'average_confidence': 0.0,
            'high_confidence_count': 0,
            'review_needed_count': 0,
        }

        # Count by field
        for change in self.changes:
            report['changes_by_field'][change.field] = \
                report['changes_by_field'].get(change.field, 0) + 1

        # Confidence stats
        confidences = [c.confidence for c in self.changes]
        if confidences:
            report['average_confidence'] = sum(confidences) / len(confidences)
            report['high_confidence_count'] = sum(1 for c in confidences if c >= 0.8)
            report['review_needed_count'] = sum(1 for c in confidences if 0.6 <= c < 0.8)

        return report

    def export_changes(self, output_path: str) -> None:
        """Export changes to JSON for review."""
        data = {
            'exported_at': datetime.now().isoformat(),
            'total_changes': len(self.changes),
            'changes': [c.to_dict() for c in self.changes]
        }

        with open(output_path, 'w') as f:
            json.dump(data, f, indent=2)


if __name__ == "__main__":
    from config import AppConfig

    # Load config
    config = AppConfig()
    config.enrichment.max_entries = 10  # Test with 10 entries
    config.enrichment.dry_run = True

    # Initialize enricher
    enricher = MetadataEnricher(config)

    # Load database
    print(f"Loading database from {config.db_path}...")
    count = enricher.load_database()
    print(f"Loaded {count} entries\n")

    # Get entries needing enrichment
    entries = enricher.get_entries_to_enrich()
    print(f"Found {len(entries)} entries needing enrichment\n")

    # Process batch
    def progress(current, total, result):
        status = "✓" if result.enriched else "✗"
        print(f"[{current}/{total}] {status} {result.entry.title[:40]}")
        if result.enriched:
            for change in result.changes:
                print(f"    {change.field}: '{change.old_value}' -> '{change.new_value}'")

    print("Processing entries...")
    results = enricher.enrich_batch(progress_callback=progress)

    # Show report
    report = enricher.get_change_report()
    print(f"\n{'='*50}")
    print("Enrichment Report")
    print(f"{'='*50}")
    print(f"Entries processed: {report['total_entries_processed']}")
    print(f"Entries enriched: {report['entries_enriched']}")
    print(f"Entries skipped: {report['entries_skipped']}")
    print(f"Total changes: {report['total_changes']}")
    print(f"Average confidence: {report['average_confidence']:.1%}")
    print(f"High confidence: {report['high_confidence_count']}")
    print(f"Needs review: {report['review_needed_count']}")

    print("\nChanges by field:")
    for field, count in report['changes_by_field'].items():
        print(f"  {field}: {count}")
