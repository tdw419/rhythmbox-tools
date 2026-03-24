#!/usr/bin/env python3
"""
Change Reviewer

Provides interactive review of proposed metadata changes.
Supports approval, rejection, and selective application of changes.
"""

import json
from dataclasses import dataclass
from typing import Optional, List, Dict, Set
from pathlib import Path
from datetime import datetime

from metadata_enricher import Change


@dataclass
class ReviewDecision:
    """A decision on a change."""
    change: Change
    approved: bool
    modified_value: Optional[str] = None
    reason: str = ""


class ChangeReviewer:
    """
    Interactive reviewer for metadata changes.
    """

    def __init__(self, changes: List[Change]):
        self.changes = changes
        self.decisions: Dict[str, ReviewDecision] = {}  # keyed by change entry+field
        self.auto_approve_threshold: float = 0.95
        self.auto_reject_fields: Set[str] = set()  # Fields to never auto-change

    def get_change_key(self, change: Change) -> str:
        """Generate unique key for a change."""
        return f"{change.entry_location}::{change.field}"

    def auto_decide(self, change: Change) -> Optional[ReviewDecision]:
        """
        Automatically decide on a change based on rules.

        Returns None if needs manual review.
        """
        key = self.get_change_key(change)

        # Never auto-approve certain fields
        if change.field in self.auto_reject_fields:
            return ReviewDecision(
                change=change,
                approved=False,
                reason=f"Field '{change.field}' is in auto-reject list"
            )

        # Auto-approve very high confidence
        if change.confidence >= self.auto_approve_threshold:
            return ReviewDecision(
                change=change,
                approved=True,
                reason=f"Auto-approved (confidence {change.confidence:.1%})"
            )

        # Needs manual review
        return None

    def review_interactive(
        self,
        start_index: int = 0,
        max_reviews: int = 0
    ) -> List[ReviewDecision]:
        """
        Interactively review changes.

        Args:
            start_index: Start from this change index
            max_reviews: Maximum reviews (0 = all)

        Returns:
            List of decisions made
        """
        decisions = []
        reviewed = 0

        for i, change in enumerate(self.changes):
            if i < start_index:
                continue
            if max_reviews > 0 and reviewed >= max_reviews:
                break

            key = self.get_change_key(change)

            # Skip if already decided
            if key in self.decisions:
                continue

            # Try auto-decide first
            auto = self.auto_decide(change)
            if auto:
                self.decisions[key] = auto
                decisions.append(auto)
                continue

            # Interactive review
            decision = self._review_single(change)
            self.decisions[key] = decision
            decisions.append(decision)
            reviewed += 1

        return decisions

    def _review_single(self, change: Change) -> ReviewDecision:
        """Review a single change interactively."""
        print("\n" + "=" * 60)
        print(f"Change Review")
        print("=" * 60)
        print(f"Entry: {change.entry_location}")
        print(f"Field: {change.field}")
        print(f"Old value: {change.old_value or '(empty)'}")
        print(f"New value: {change.new_value}")
        print(f"Confidence: {change.confidence:.1%}")
        print(f"Source: {change.source}")
        print("-" * 60)

        while True:
            response = input("Approve? [y/n/s/q/e] (yes/no/skip/quit/edit): ").strip().lower()

            if response in ('y', 'yes'):
                return ReviewDecision(change=change, approved=True)
            elif response in ('n', 'no'):
                reason = input("Reason (optional): ").strip()
                return ReviewDecision(change=change, approved=False, reason=reason)
            elif response in ('s', 'skip'):
                return ReviewDecision(
                    change=change,
                    approved=False,
                    reason="Skipped by user"
                )
            elif response in ('q', 'quit'):
                raise KeyboardInterrupt("Review cancelled by user")
            elif response in ('e', 'edit'):
                new_value = input(f"Enter new value for {change.field}: ").strip()
                if new_value:
                    return ReviewDecision(
                        change=change,
                        approved=True,
                        modified_value=new_value,
                        reason="Manually edited"
                    )
            else:
                print("Invalid response. Use: y/n/s/q/e")

    def get_approved_changes(self) -> List[Change]:
        """Get all approved changes."""
        approved = []
        for change in self.changes:
            key = self.get_change_key(change)
            decision = self.decisions.get(key)
            if decision and decision.approved:
                if decision.modified_value:
                    # Create new change with modified value
                    change = Change(
                        entry_location=change.entry_location,
                        field=change.field,
                        old_value=change.old_value,
                        new_value=decision.modified_value,
                        confidence=change.confidence,
                        source=change.source,
                        source_id=change.source_id
                    )
                approved.append(change)
        return approved

    def get_rejected_changes(self) -> List[Change]:
        """Get all rejected changes."""
        rejected = []
        for change in self.changes:
            key = self.get_change_key(change)
            decision = self.decisions.get(key)
            if decision and not decision.approved:
                rejected.append(change)
        return rejected

    def get_pending_changes(self) -> List[Change]:
        """Get changes that haven't been reviewed."""
        pending = []
        for change in self.changes:
            key = self.get_change_key(change)
            if key not in self.decisions:
                pending.append(change)
        return pending

    def generate_report(self) -> str:
        """Generate a text report of review status."""
        approved = len(self.get_approved_changes())
        rejected = len(self.get_rejected_changes())
        pending = len(self.get_pending_changes())
        total = len(self.changes)

        lines = [
            "=" * 60,
            "Change Review Report",
            "=" * 60,
            f"Total changes: {total}",
            f"Approved: {approved} ({approved/total*100:.1f}%)" if total else "No changes",
            f"Rejected: {rejected} ({rejected/total*100:.1f}%)" if total else "",
            f"Pending: {pending}",
            "",
        ]

        if approved > 0:
            lines.append("Approved changes:")
            for change in self.get_approved_changes()[:10]:
                lines.append(f"  {change.field}: '{change.old_value}' -> '{change.new_value}'")
            if approved > 10:
                lines.append(f"  ... and {approved - 10} more")

        return "\n".join(lines)

    def save_decisions(self, path: str) -> None:
        """Save review decisions to file."""
        data = {
            'saved_at': datetime.now().isoformat(),
            'total_changes': len(self.changes),
            'decisions': {}
        }

        for key, decision in self.decisions.items():
            data['decisions'][key] = {
                'approved': decision.approved,
                'modified_value': decision.modified_value,
                'reason': decision.reason,
                'change': {
                    'entry_location': decision.change.entry_location,
                    'field': decision.change.field,
                    'old_value': decision.change.old_value,
                    'new_value': decision.change.new_value,
                    'confidence': decision.change.confidence,
                    'source': decision.change.source,
                }
            }

        with open(path, 'w') as f:
            json.dump(data, f, indent=2)

    def load_decisions(self, path: str) -> None:
        """Load review decisions from file."""
        with open(path, 'r') as f:
            data = json.load(f)

        for key, dec_data in data.get('decisions', {}).items():
            change_data = dec_data['change']
            change = Change(
                entry_location=change_data['entry_location'],
                field=change_data['field'],
                old_value=change_data['old_value'],
                new_value=change_data['new_value'],
                confidence=change_data['confidence'],
                source=change_data['source'],
                source_id=change_data.get('source_id', '')
            )
            self.decisions[key] = ReviewDecision(
                change=change,
                approved=dec_data['approved'],
                modified_value=dec_data.get('modified_value'),
                reason=dec_data.get('reason', '')
            )


def quick_review(
    changes: List[Change],
    min_confidence: float = 0.8,
    interactive: bool = False
) -> List[Change]:
    """
    Quick review of changes.

    Args:
        changes: Changes to review
        min_confidence: Auto-approve above this threshold
        interactive: Prompt for low-confidence changes

    Returns:
        List of approved changes
    """
    reviewer = ChangeReviewer(changes)
    reviewer.auto_approve_threshold = min_confidence

    if interactive:
        reviewer.review_interactive()
    else:
        # Auto-decide all
        for change in changes:
            key = reviewer.get_change_key(change)
            if key not in reviewer.decisions:
                auto = reviewer.auto_decide(change)
                if auto:
                    reviewer.decisions[key] = auto
                else:
                    # Reject low-confidence by default in non-interactive mode
                    reviewer.decisions[key] = ReviewDecision(
                        change=change,
                        approved=False,
                        reason=f"Low confidence ({change.confidence:.1%})"
                    )

    return reviewer.get_approved_changes()


if __name__ == "__main__":
    # Demo with sample changes
    sample_changes = [
        Change(
            entry_location="file:///music/song1.mp3",
            field="genre",
            old_value="default",
            new_value="Rock",
            confidence=0.95,
            source="itunes",
            source_id="itunes:123"
        ),
        Change(
            entry_location="file:///music/song2.mp3",
            field="album",
            old_value=None,
            new_value="Greatest Hits",
            confidence=0.72,
            source="itunes",
            source_id="itunes:456"
        ),
    ]

    reviewer = ChangeReviewer(sample_changes)
    reviewer.auto_approve_threshold = 0.90

    # Auto-decide
    for change in sample_changes:
        key = reviewer.get_change_key(change)
        decision = reviewer.auto_decide(change)
        if decision:
            reviewer.decisions[key] = decision
            status = "APPROVED" if decision.approved else "REJECTED"
            print(f"{status}: {change.field} = '{change.new_value}' ({change.confidence:.0%})")

    print(reviewer.generate_report())
