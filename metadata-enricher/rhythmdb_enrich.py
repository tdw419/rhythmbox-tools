#!/usr/bin/env python3
"""
Rhythmbox Database Metadata Enrichment Tool

Enriches Rhythmbox library metadata using iTunes Search API.

Usage:
    rhythmdb_enrich.py [options]

Examples:
    # Dry run - see what would change
    rhythmdb_enrich.py --dry-run

    # Enrich with auto-approve (high confidence only)
    rhythmdb_enrich.py --min-confidence 90

    # Interactive review mode
    rhythmdb_enrich.py --review

    # Enrich specific fields only
    rhythmdb_enrich.py --fields genre,artist --dry-run
"""

import argparse
import sys
from pathlib import Path
from typing import Optional, List

from config import AppConfig
from rhythmdb_parser import RhythmDBParser
from backup_utils import create_backup, BackupInfo
from metadata_enricher import MetadataEnricher, EnrichmentResult
from change_reviewer import ChangeReviewer, quick_review


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Enrich Rhythmbox database metadata",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  rhythmdb_enrich.py --dry-run                    Preview changes
  rhythmdb_enrich.py --min-confidence 90          Auto-approve 90%+ matches
  rhythmdb_enrich.py --review                     Interactive review mode
  rhythmdb_enrich.py --fields genre,artist        Only enrich specific fields
  rhythmdb_enrich.py --max-entries 100            Limit processing
"""
    )

    # Input/Output
    parser.add_argument(
        '--input', '-i',
        default=None,
        help='Input database path (default: ~/.local/share/rhythmbox/rhythmdb.xml)'
    )
    parser.add_argument(
        '--output', '-o',
        default=None,
        help='Output database path (default: overwrite input)'
    )
    parser.add_argument(
        '--backup-dir',
        default=None,
        help='Backup directory (default: same as input/backups)'
    )

    # Processing options
    parser.add_argument(
        '--dry-run', '-n',
        action='store_true',
        help='Show what would change without modifying files'
    )
    parser.add_argument(
        '--fields', '-f',
        default='genre,artist,album,date',
        help='Comma-separated fields to enrich (default: genre,artist,album,date)'
    )
    parser.add_argument(
        '--max-entries', '-m',
        type=int,
        default=0,
        help='Maximum entries to process (0 = unlimited)'
    )

    # Confidence thresholds
    parser.add_argument(
        '--min-confidence', '-c',
        type=int,
        default=80,
        help='Minimum confidence %% to auto-apply (default: 80)'
    )
    parser.add_argument(
        '--review',
        action='store_true',
        help='Interactive review mode for low-confidence matches'
    )

    # Output options
    parser.add_argument(
        '--report',
        default=None,
        help='Save change report to file (JSON)'
    )
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Show detailed progress'
    )
    parser.add_argument(
        '--quiet', '-q',
        action='store_true',
        help='Minimal output'
    )

    return parser.parse_args()


def print_progress(current: int, total: int, result: EnrichmentResult, verbose: bool):
    """Progress callback for enrichment."""
    status = "✓" if result.enriched else "✗"
    title = result.entry.title[:40] if result.entry.title else "Unknown"

    if result.enriched:
        print(f"[{current}/{total}] {status} {title}")
        if verbose:
            for change in result.changes:
                old = change.old_value or "(empty)"
                print(f"    {change.field}: '{old}' → '{change.new_value}'")
    elif verbose:
        print(f"[{current}/{total}] {status} {title} ({result.skip_reason})")


def main() -> int:
    """Main entry point."""
    args = parse_args()

    # Build config from args
    config = AppConfig()

    if args.input:
        config.db_path = Path(args.input).expanduser().resolve()
    if args.backup_dir:
        config.backup_dir = Path(args.backup_dir).expanduser().resolve()
    if args.output:
        config.output_path = Path(args.output).expanduser().resolve()

    config.enrichment.fields = [f.strip() for f in args.fields.split(',')]
    config.enrichment.max_entries = args.max_entries
    config.enrichment.dry_run = args.dry_run
    config.matching.min_confidence_auto = args.min_confidence

    verbose = args.verbose
    quiet = args.quiet

    # Load database
    if not quiet:
        print(f"Loading database from {config.db_path}...")

    enricher = MetadataEnricher(config)
    try:
        count = enricher.load_database(str(config.db_path))
    except FileNotFoundError:
        print(f"Error: Database not found: {config.db_path}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error loading database: {e}", file=sys.stderr)
        return 1

    if not quiet:
        print(f"Loaded {count} entries")

    # Get stats
    entries_to_enrich = enricher.get_entries_to_enrich()
    if not quiet:
        print(f"Found {len(entries_to_enrich)} entries needing enrichment")

    if len(entries_to_enrich) == 0:
        print("Nothing to enrich!")
        return 0

    # Create backup (unless dry run)
    backup_info: Optional[BackupInfo] = None
    if not args.dry_run:
        if not quiet:
            print("Creating backup...")
        try:
            backup_info = create_backup(str(config.db_path), str(config.backup_dir))
            if not quiet:
                print(f"Backup created: {backup_info.path}")
        except Exception as e:
            print(f"Error creating backup: {e}", file=sys.stderr)
            return 1

    # Process entries
    if not quiet:
        print(f"\nProcessing entries (min confidence: {args.min_confidence}%)...")

    def progress_cb(cur, tot, res):
        if not quiet:
            print_progress(cur, tot, res, verbose)

    results = enricher.enrich_batch(progress_callback=progress_cb)

    # Generate report
    report = enricher.get_change_report()

    if not quiet:
        print(f"\n{'='*60}")
        print("Enrichment Report")
        print(f"{'='*60}")
        print(f"Entries processed: {report['total_entries_processed']}")
        print(f"Entries enriched: {report['entries_enriched']}")
        print(f"Entries skipped: {report['entries_skipped']}")
        print(f"Total changes: {report['total_changes']}")

        if report['total_changes'] > 0:
            print(f"Average confidence: {report['average_confidence']:.1%}")
            print(f"High confidence: {report['high_confidence_count']}")
            print(f"Needs review: {report['review_needed_count']}")

            print("\nChanges by field:")
            for field, count in report['changes_by_field'].items():
                print(f"  {field}: {count}")

    # Save report if requested
    if args.report:
        enricher.export_changes(args.report)
        if not quiet:
            print(f"\nReport saved to {args.report}")

    # Review changes if requested
    if args.review and enricher.changes:
        if not quiet:
            print(f"\n{'='*60}")
            print("Interactive Review")
            print(f"{'='*60}")

        reviewer = ChangeReviewer(enricher.changes)
        reviewer.auto_approve_threshold = args.min_confidence / 100

        try:
            reviewer.review_interactive()
            enricher.changes = reviewer.get_approved_changes()

            if not quiet:
                print(reviewer.generate_report())

        except KeyboardInterrupt:
            print("\nReview cancelled. No changes applied.")
            return 1

    # Apply changes (unless dry run)
    if args.dry_run:
        if not quiet:
            print(f"\n[DRY RUN] Would apply {len(enricher.changes)} changes")
    elif enricher.changes:
        if not quiet:
            print(f"\nApplying {len(enricher.changes)} changes...")

        output_path = str(config.output_path) if config.output_path else None
        applied = enricher.apply_changes(output_path=output_path)

        if not quiet:
            print(f"Applied {applied} changes to database")

            if backup_info:
                print(f"\nBackup available at: {backup_info.path}")
                print("To restore: cp {backup_info.path} {config.db_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
