#!/usr/bin/env python3
"""
Configuration for Rhythmbox Metadata Enrichment

Contains API settings, rate limits, and field mappings.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from pathlib import Path


@dataclass
class MusicBrainzConfig:
    """Configuration for MusicBrainz API."""
    # API endpoints
    base_url: str = "https://musicbrainz.org/ws/2"
    cover_art_url: str = "https://coverartarchive.org"

    # Rate limiting (MusicBrainz requires 1 req/sec for unidentified clients)
    rate_limit_per_second: float = 1.0
    burst_limit: int = 1

    # Identification (required by MusicBrainz API policy)
    app_name: str = "RhythmboxMetadataEnricher"
    version: str = "1.0.0"
    contact: str = "user@example.com"  # Should be set by user

    # Request settings
    timeout_seconds: int = 30
    max_retries: int = 3
    retry_backoff_factor: float = 2.0

    # Caching
    cache_dir: Optional[Path] = None
    cache_ttl_days: int = 30
    cache_max_size_mb: int = 100

    @property
    def user_agent(self) -> str:
        """Build User-Agent string per MusicBrainz requirements."""
        return f"{self.app_name}/{self.version} ({self.contact})"


@dataclass
class MatchingConfig:
    """Configuration for song matching algorithm."""

    # Minimum confidence to auto-apply (0.0 - 1.0)
    min_confidence_auto: float = 0.80
    min_confidence_review: float = 0.60

    # Scoring weights
    weight_title: float = 0.40
    weight_artist: float = 0.30
    weight_album: float = 0.15
    weight_duration: float = 0.15

    # Duration tolerance (seconds)
    duration_tolerance: int = 10

    # Fuzzy matching threshold (0-100)
    fuzzy_threshold: int = 80

    # Maximum candidates to return
    max_candidates: int = 5


@dataclass
class EnrichmentConfig:
    """Configuration for enrichment workflow."""

    # Which fields to enrich
    fields: List[str] = field(default_factory=lambda: [
        'genre', 'artist', 'album', 'date', 'track_number'
    ])

    # Preserve existing values (don't overwrite)
    preserve_existing: bool = True

    # Batch size for processing
    batch_size: int = 100

    # Progress reporting interval
    progress_interval: int = 50

    # Dry run mode (no writes)
    dry_run: bool = False

    # Create backup before enrichment
    create_backup: bool = True

    # Maximum entries to process (0 = unlimited)
    max_entries: int = 0


@dataclass
class AppConfig:
    """Main application configuration."""

    musicbrainz: MusicBrainzConfig = field(default_factory=MusicBrainzConfig)
    matching: MatchingConfig = field(default_factory=MatchingConfig)
    enrichment: EnrichmentConfig = field(default_factory=EnrichmentConfig)

    # Database paths
    db_path: Path = field(
        default_factory=lambda: Path.home() / ".local/share/rhythmbox/rhythmdb.xml"
    )
    backup_dir: Optional[Path] = None

    # Output
    output_path: Optional[Path] = None
    report_path: Optional[Path] = None

    def __post_init__(self):
        if self.backup_dir is None:
            self.backup_dir = self.db_path.parent / "backups"


# Genre mappings from MusicBrainz tags to common genres
GENRE_MAPPINGS: Dict[str, str] = {
    # Rock
    'rock': 'Rock',
    'hard rock': 'Rock',
    'soft rock': 'Rock',
    'classic rock': 'Classic Rock',
    'alternative rock': 'Alternative',
    'indie rock': 'Indie',
    'punk rock': 'Punk',

    # Pop
    'pop': 'Pop',
    'dance pop': 'Pop',
    'synthpop': 'Electronic',
    'power pop': 'Pop',

    # Electronic
    'electronic': 'Electronic',
    'electronica': 'Electronic',
    'house': 'Electronic',
    'techno': 'Electronic',
    'trance': 'Electronic',
    'dubstep': 'Electronic',
    'ambient': 'Ambient',

    # Hip Hop / R&B
    'hip hop': 'Hip-Hop',
    'hip-hop': 'Hip-Hop',
    'rap': 'Hip-Hop',
    'r&b': 'R&B',
    'rhythm and blues': 'R&B',
    'soul': 'Soul',

    # Jazz & Blues
    'jazz': 'Jazz',
    'smooth jazz': 'Jazz',
    'blues': 'Blues',

    # Country & Folk
    'country': 'Country',
    'folk': 'Folk',
    'americana': 'Folk',
    'bluegrass': 'Country',

    # Classical
    'classical': 'Classical',
    'opera': 'Classical',
    'orchestral': 'Classical',

    # Metal
    'metal': 'Metal',
    'heavy metal': 'Metal',
    'death metal': 'Metal',
    'thrash metal': 'Metal',

    # World
    'world': 'World',
    'latin': 'Latin',
    'reggae': 'Reggae',
    'afrobeat': 'World',

    # Jewish/Hebrew (common in this library)
    'jewish': 'Jewish',
    'hebrew': 'Jewish',
    'klezmer': 'Jewish',
    'israeli': 'Israeli',
    'chasidic': 'Jewish',
    'religious': 'Religious',
    'worship': 'Worship',

    # Other
    'soundtrack': 'Soundtrack',
    'soundtrack/score': 'Soundtrack',
    'score': 'Soundtrack',
    'musical': 'Musical',
    'christmas': 'Holiday',
    'holiday': 'Holiday',
    'comedy': 'Comedy',
    'spoken word': 'Spoken Word',
    'audiobook': 'Audiobook',
    'podcast': 'Podcast',
    'children': 'Children',
    "children's": 'Children',
}

# Fields that MusicBrainz can provide
MUSICBRAINZ_FIELDS = {
    'title': 'title',
    'artist': 'artist-credit[0].name',
    'album': 'release.title',
    'date': 'release.date',
    'track_number': 'position',
    'genre': 'tags',  # Requires additional request
    'duration': 'length',
}


def load_config(config_path: Optional[Path] = None) -> AppConfig:
    """
    Load configuration from file or return defaults.

    Args:
        config_path: Path to config file (JSON or YAML)

    Returns:
        AppConfig instance
    """
    # For now, return defaults
    # TODO: Implement file loading if needed
    return AppConfig()


if __name__ == "__main__":
    config = AppConfig()
    print("MusicBrainz User-Agent:")
    print(f"  {config.musicbrainz.user_agent}")
    print(f"\nRate limit: {config.musicbrainz.rate_limit_per_second} req/sec")
    print(f"Min confidence (auto): {config.matching.min_confidence_auto}")
    print(f"Database: {config.db_path}")
    print(f"Backup dir: {config.backup_dir}")
