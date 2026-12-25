# RWKV Alternating Review Order

An Anki desktop add-on that alternates **lowest current retrievability (R)**
with **a random eligible review**.

**Requires the RWKV Instant Anki fork.** Tested on Windows with the
`26.5+fsrs7` build of [JSchoreels/anki](https://github.com/JSchoreels/anki).
Standard Anki, AnkiMobile, and AnkiDroid are not supported. This add-on uses
internal fork APIs, so compatibility with other builds is not guaranteed.

## Install

1. Download `RWKV-Alternating-Review-Order.ankiaddon` from the
   [latest release](https://github.com/sommepo/rwkv-alternating-review-order/releases/latest).
2. In Anki, open **Tools → Add-ons → Install from file** and select the download.
3. Restart Anki. Enable RWKV Instant in the selected deck's options.

The add-on is enabled by default. Use **Tools → RWKV: alternate lowest R / random**
to switch it on or off. Changes apply from the next card. Use
**Tools → RWKV alternating order: status** to see the last selection and pool size.

This is the first test release. Please report problems in
[Issues](https://github.com/sommepo/rwkv-alternating-review-order/issues), including
your Anki build and the message shown in the status dialog.

## How it works

Each review session starts with lowest R, then random, then lowest R again.
Every answer to a card that the add-on chose advances the phase, including Again.
That covers the relearning cards the fork keeps in the review queue.
New and learning answers do not advance it. Undo and redo restore the phase
using the current review log. Leaving the reviewer or toggling the add-on resets
the sequence.

RWKV Instant can change every card's retrievability after an answer. While this
add-on is active, it asks the fork to refresh the **full active deck's scores
after every answer** and waits for that refresh before selecting the next card.
It bypasses partial candidate refresh. The next choice uses the updated scores
and the newly eligible queue, so there is no fixed sequence prepared in advance.
Full refreshes can add a pause between cards on large decks.

Random choices are uniform among scored review cards admitted to the native
scheduler queue. Daily limits, sibling burying, selected deck scope, and RWKV
repeat/eligibility guards still apply. If limits restrict the gathered queue,
the random pool is restricted too. Lowest R is also chosen within that pool.

New and learning cards retain the fork's priority and mixing behavior. Filtered
decks retain their normal order. Unscored cards at the head of the queue are left
to the native scheduler. The add-on changes the in-memory queue through the
fork's queue API; it does not rewrite card fields, due dates, deck options, or R
predictions.

## If something goes wrong

An unavailable or stale score refresh disables alternating order for the current
run and shows a message. The native scheduler then handles selection. Check the
status menu for the reason. Restart Anki after resolving the problem to retry.

To return to normal behavior, turn the Tools toggle off. You can also disable
the add-on in **Tools → Add-ons** and restart Anki.

## Development

Python 3.10 or newer is sufficient for the portable tests and packaging:

```sh
python -m unittest discover -s tests -v
python scripts/build.py
```

The package and its SHA-256 checksum are written to `dist/`. Packaging uses an
explicit list of files and fixed archive timestamps.

The backend and integration tests require the actual fork's Python packages and
a matching Python version. For the tested Windows build, use Python 3.13 and set
`ANKI_APP_DIR` to the installation directory containing `app_packages`:

```powershell
$env:ANKI_APP_DIR = 'D:\Apps\Anki'
python -m unittest discover -s tests -v
```

Without that environment variable, those tests are skipped. They create
temporary collections and do not access a personal profile. The first release
was checked with 13 backend/integration tests covering queue promotion and
answering, changing R values, undo/redo, limits, burying, learning priority,
refresh timing, and fallback behavior. CI runs the portable tests and package
build; it does not validate the RWKV model or replace testing with the fork.

## License

GNU Affero General Public License, version 3 or later. See [LICENSE](LICENSE).
This is an independent add-on and is not an official Anki release.
