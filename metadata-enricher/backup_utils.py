#!/usr/bin/env python3
"""
Backup Utilities for Rhythmbox Database

Provides safe backup and restore functionality with checksums.
"""

import shutil
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple
from dataclasses import dataclass


@dataclass
class BackupInfo:
    """Information about a backup."""
    path: Path
    original_path: Path
    checksum: str
    timestamp: datetime
    size: int

    def verify(self) -> bool:
        """Verify the backup file's checksum."""
        return compute_checksum(self.path) == self.checksum


def compute_checksum(file_path: Path) -> str:
    """Compute SHA256 checksum of a file."""
    sha256 = hashlib.sha256()
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            sha256.update(chunk)
    return sha256.hexdigest()


def create_backup(
    db_path: str,
    backup_dir: Optional[str] = None,
    prefix: str = "rhythmdb"
) -> BackupInfo:
    """
    Create a timestamped backup of the database.

    Args:
        db_path: Path to the rhythmdb.xml file
        backup_dir: Directory for backups. Default: same as db_path
        prefix: Prefix for backup filename

    Returns:
        BackupInfo with backup details
    """
    source = Path(db_path).expanduser().resolve()

    if not source.exists():
        raise FileNotFoundError(f"Database not found: {source}")

    # Determine backup directory
    if backup_dir:
        backup_path = Path(backup_dir).expanduser().resolve()
        backup_path.mkdir(parents=True, exist_ok=True)
    else:
        backup_path = source.parent / "backups"
        backup_path.mkdir(exist_ok=True)

    # Generate backup filename with timestamp
    timestamp = datetime.now()
    timestamp_str = timestamp.strftime("%Y%m%d_%H%M%S")
    backup_file = backup_path / f"{prefix}_{timestamp_str}.xml"

    # Copy file
    shutil.copy2(source, backup_file)

    # Compute checksum
    checksum = compute_checksum(backup_file)

    # Save checksum to companion file
    checksum_file = backup_file.with_suffix('.sha256')
    checksum_file.write_text(f"{checksum}  {backup_file.name}\n")

    return BackupInfo(
        path=backup_file,
        original_path=source,
        checksum=checksum,
        timestamp=timestamp,
        size=backup_file.stat().st_size
    )


def restore_backup(backup_info: BackupInfo, target_path: Optional[str] = None) -> Path:
    """
    Restore a backup to the target location.

    Args:
        backup_info: BackupInfo from create_backup or load_backup_info
        target_path: Where to restore. Default: original location

    Returns:
        Path to restored file
    """
    if not backup_info.verify():
        raise ValueError(f"Backup checksum verification failed: {backup_info.path}")

    target = Path(target_path) if target_path else backup_info.original_path

    # Create backup of current file before overwriting
    if target.exists():
        current_backup = target.with_suffix('.xml.before_restore')
        shutil.copy2(target, current_backup)

    shutil.copy2(backup_info.path, target)
    return target


def load_backup_info(backup_path: str) -> BackupInfo:
    """
    Load backup info from a backup file.

    Args:
        backup_path: Path to the backup .xml file

    Returns:
        BackupInfo with details
    """
    backup_file = Path(backup_path).expanduser().resolve()

    if not backup_file.exists():
        raise FileNotFoundError(f"Backup not found: {backup_file}")

    # Try to load checksum from companion file
    checksum_file = backup_file.with_suffix('.sha256')
    if checksum_file.exists():
        checksum = checksum_file.read_text().split()[0]
    else:
        checksum = compute_checksum(backup_file)

    # Extract timestamp from filename
    filename = backup_file.stem  # without .xml
    parts = filename.split('_')
    if len(parts) >= 3:
        try:
            timestamp_str = '_'.join(parts[-2:])
            timestamp = datetime.strptime(timestamp_str, "%Y%m%d_%H%M%S")
        except ValueError:
            timestamp = datetime.fromtimestamp(backup_file.stat().st_mtime)
    else:
        timestamp = datetime.fromtimestamp(backup_file.stat().st_mtime)

    return BackupInfo(
        path=backup_file,
        original_path=Path.home() / ".local/share/rhythmbox/rhythmdb.xml",
        checksum=checksum,
        timestamp=timestamp,
        size=backup_file.stat().st_size
    )


def list_backups(backup_dir: str, prefix: str = "rhythmdb") -> list[BackupInfo]:
    """
    List all backups in a directory.

    Args:
        backup_dir: Directory containing backups
        prefix: Backup filename prefix

    Returns:
        List of BackupInfo objects, sorted by timestamp (newest first)
    """
    backup_path = Path(backup_dir).expanduser().resolve()

    if not backup_path.exists():
        return []

    backups = []
    for f in backup_path.glob(f"{prefix}_*.xml"):
        try:
            info = load_backup_info(str(f))
            backups.append(info)
        except Exception:
            continue

    return sorted(backups, key=lambda b: b.timestamp, reverse=True)


def prune_old_backups(
    backup_dir: str,
    keep_count: int = 10,
    prefix: str = "rhythmdb",
    dry_run: bool = False
) -> list[Path]:
    """
    Remove old backups, keeping only the most recent.

    Args:
        backup_dir: Directory containing backups
        keep_count: Number of backups to keep
        prefix: Backup filename prefix
        dry_run: If True, don't actually delete

    Returns:
        List of removed backup paths
    """
    backups = list_backups(backup_dir, prefix)

    if len(backups) <= keep_count:
        return []

    to_remove = backups[keep_count:]
    removed = []

    for backup in to_remove:
        if not dry_run:
            backup.path.unlink(missing_ok=True)
            backup.path.with_suffix('.sha256').unlink(missing_ok=True)
        removed.append(backup.path)

    return removed


if __name__ == "__main__":
    import sys

    db_path = Path.home() / ".local/share/rhythmbox/rhythmdb.xml"

    if len(sys.argv) > 1 and sys.argv[1] == "list":
        backups = list_backups(db_path.parent / "backups")
        print(f"Found {len(backups)} backups:")
        for b in backups:
            print(f"  {b.timestamp}: {b.path.name} ({b.size:,} bytes)")
    elif len(sys.argv) > 1 and sys.argv[1] == "prune":
        removed = prune_old_backups(db_path.parent / "backups", keep_count=5)
        print(f"Removed {len(removed)} old backups")
    else:
        print(f"Creating backup of {db_path}...")
        info = create_backup(str(db_path))
        print(f"Backup created: {info.path}")
        print(f"Checksum: {info.checksum}")
        print(f"Size: {info.size:,} bytes")
        print(f"Verified: {info.verify()}")
