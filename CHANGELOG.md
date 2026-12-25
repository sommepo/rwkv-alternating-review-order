# Changelog

## 0.2.0

- Fixed: "random" could come up several times in a row. The fork keeps
  relearning cards in the review queue, and answers to them did not count
  towards the alternation. Every answer to a card that the add-on chose now counts.
- Fixed: on fork builds that moved the RWKV code into `aqt/rwkv/` (seen on
  26.11b1+fsrs7 build 127), decks with "precompute next card" switched on got
  a partial score refresh instead of a full one.
- Tested with 26.11b1+fsrs7 build 127 on Windows.

## 0.1.0

- Alternate lowest current RWKV R with a random eligible scheduled review.
- Wait for a full active-deck score refresh after every answer.
- Preserve native new/learning priority, limits, and sibling burying.
- Restore the alternation phase on undo/redo using the review log.
- Add Tools-menu toggle, status dialog, and stale-score fallback.

Initial test release for the RWKV Instant fork, tested with `26.5+fsrs7` on Windows.
