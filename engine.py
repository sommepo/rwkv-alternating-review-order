# SPDX-License-Identifier: AGPL-3.0-or-later
"""Queue selection, independent of Qt. No card or deck data is edited here."""

import math
import random


class Session:
    """Works out whose turn it is: lowest R or random."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.key = None
        self.picks = []
        self.last = None

    def mode(self, col, deck_id):
        key = (id(col), deck_id)
        if key != self.key:
            self.key = key
            self.picks = []
        return "random" if self._answered(col) % 2 else "lowest R"

    def record(self, col, card_id):
        """Remember a chosen card and the newest review-log entry at that time."""
        newest = col.db.scalar("select coalesce(max(id), 0) from revlog")
        if (card_id, newest) not in self.picks:
            self.picks.append((card_id, newest))

    def _answered(self, col):
        """Count the chosen cards that have been answered.

        The review type in the log cannot be used: the fork also puts
        relearning cards in the review queue (type 2), and early reviews are
        logged as type 3. Reading the live log makes undo and redo restore the
        phase. New and learning cards are never chosen, so they do not count.
        """
        if not self.picks:
            return 0
        rows = col.db.all(
            "select id, cid from revlog where id > ? and ease > 0 order by id",
            min(newest for _, newest in self.picks),
        )
        answers = set()
        for card_id, newest in self.picks:
            answers.add(next((i for i, cid in rows if cid == card_id and i > newest), None))
        answers.discard(None)
        return len(answers)


def select_and_promote(col, scores, mode, rng=random):
    sched = col.sched
    # Fetching two avoids the backend's mark-top-card-shown side effect.
    head = sched.get_queued_cards_without_states(fetch_limit=2)
    if not head.cards or head.cards[0].card.queue != 2:
        return None  # Preserve native new/learning priority and mixing.
    total = head.new_count + head.learning_count + head.review_count
    pool = sched.get_queued_cards_without_states(fetch_limit=max(2, total))
    candidates = [
        item.card.id for item in pool.cards
        if item.card.queue == 2
        and item.card.id in scores
        and math.isfinite(scores[item.card.id])
        and 0 <= scores[item.card.id] <= 1
    ]
    if not candidates or head.cards[0].card.id not in scores:
        return None  # Leave unsupported/unscored cards to the native scheduler.
    selected = (rng.choice(candidates) if mode == "random" else
                min(candidates, key=lambda cid: (scores[cid], cid)))
    # Use the real queue API: merely swapping the displayed card would fail
    # the backend's "not at top of queue" check when answering it.
    if selected != head.cards[0].card.id:
        sched.rebuild_queued_cards_preserving_current_card(selected)
    return {"mode": mode, "card_id": selected,
            "retrievability": scores[selected], "pool_size": len(candidates)}
