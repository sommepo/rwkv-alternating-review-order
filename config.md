Enable or disable through **Tools → RWKV: alternate lowest R / random**.

Requires the RWKV Instant fork and RWKV Instant enabled for the selected deck.
Changes take effect from the next card. A review session starts with lowest R,
then random, then lowest R. Every answer to a card the add-on chose advances the
phase; new/learning answers do not. Undo/redo restore it using the live review log.

Every answer triggers the fork's full active-deck score refresh, completed before
the next selection. Partial candidate refresh is bypassed while enabled. This
can add a pause between cards on a large deck.

Random selection is uniform over scored review cards admitted to the current
native queue, after deck limits, sibling burying and RWKV eligibility/repeat guards.
It does not sample suspended cards, other decks, or cards outside the gathered
queue when daily limits restrict it. New/learning cards keep native priority;
filtered decks retain their native order. No card fields, due dates, deck options,
or model predictions are changed by this add-on.

**Tools → RWKV alternating order: status** shows the last choice and pool size.
An unavailable or stale refresh disables the add-on for the current run and
shows a message. Restart Anki to retry. Disable or remove the add-on and restart
to return entirely to the fork's normal behavior.
