# SPDX-License-Identifier: AGPL-3.0-or-later
"""Queue selection, independent of Qt. No card or deck data is edited here."""

import math
import random


class Session:
    def __init__(self):
        self.reset()

    def reset(self):
        self.key = None
        self.baseline = None
        self.last = None

    def mode(self, col, deck_id):
        key = (id(col), deck_id)
        if key != self.key:
            self.key = key
            self.baseline = col.db.scalar("select coalesce(max(id), 0) from revlog")
        # Live revlog makes undo/redo restore the phase automatically. Learning,
        # relearning, new cards and manual rescheduling do not advance it.
        answered = col.db.scalar(
            "select count(*) from revlog where id > ? and type = 1 and ease > 0",
            self.baseline,
        )
        return "random" if answered % 2 else "lowest R"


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
