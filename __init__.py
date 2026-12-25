# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alternating review order for the RWKV Instant Anki fork."""

import functools
import logging

from aqt import gui_hooks, mw
from aqt.qt import QAction
from aqt.utils import showInfo, tooltip

from .engine import Session, select_and_promote

logger = logging.getLogger(__name__)
session = Session()
_config = mw.addonManager.getConfig(__name__) or {}
enabled = bool(_config.get("enabled", True))
failure = None
_patches = []
PARTIAL_REFRESH = (
    "_candidate_refreshed_rwkv_review_queue_async_work",
    "_candidate_refreshed_rwkv_review_queue_scores_for_deck",
)

try:
    import aqt.rwkv_scheduler as rwkv
    from aqt.reviewer import Reviewer
    from anki.scheduler.v3 import Scheduler

    for name in (
        "reviewer_queue_order_enabled", "reviewer_queue_order_refresh_due",
        "reviewer_queue_order_refresh_before_next_card",
        "_reviewer_backend_state_generation", "_rwkv_review_queue_score_maps",
        "_rwkv_review_queue_score_generations",
    ):
        if not hasattr(rwkv, name):
            raise RuntimeError("Missing RWKV API: " + name)
    # Newer builds keep the scoring code in aqt/rwkv/, and aqt.rwkv_scheduler
    # only re-exports the names. The fork calls the two partial-refresh
    # functions through their own module, so that is where they must be
    # replaced. Older builds have everything in aqt.rwkv_scheduler.
    try:
        from aqt.rwkv import queue_scores as scoring
    except ImportError:
        scoring = rwkv
    for name in PARTIAL_REFRESH:
        if not hasattr(scoring, name):
            raise RuntimeError("Missing RWKV API: " + name)
    if not hasattr(Scheduler, "rebuild_queued_cards_preserving_current_card"):
        raise RuntimeError("This fork has no queue promotion API")
except Exception as exc:
    failure = str(exc)
    enabled = False


def active(reviewer):
    if not (enabled and failure is None and rwkv.reviewer_queue_order_enabled(reviewer)):
        return False
    # Filtered decks have their own ordering and rescheduling semantics.
    return not reviewer.mw.col.decks.current().get("dyn", False)


def patch(obj, name, make_wrapper):
    original = getattr(obj, name)
    replacement = functools.wraps(original)(make_wrapper(original))
    setattr(obj, name, replacement)
    _patches.append((obj, name, original, replacement))


def force_refresh(original):
    def wrapped(reviewer):
        return True if active(reviewer) else original(reviewer)
    return wrapped


def full_refresh(original):
    def wrapped(*args, **kwargs):
        # Returning None takes the fork's normal full-deck scoring path.
        if active(kwargs["reviewer"]):
            return None
        return original(*args, **kwargs)
    return wrapped


def choose_next(original):
    def wrapped(reviewer):
        session.last = None
        if active(reviewer):
            try:
                col = reviewer.mw.col
                deck_id = col.decks.get_current_id()
                generation = rwkv._reviewer_backend_state_generation()
                if (generation is None or
                    rwkv._rwkv_review_queue_score_generations.get(deck_id) != generation):
                    raise RuntimeError("The full RWKV score refresh was unavailable or stale")
                scores = rwkv._rwkv_review_queue_score_maps.get(deck_id, {})
                mode = session.mode(col, deck_id)
                session.last = select_and_promote(col, scores, mode)
                if session.last:
                    session.record(col, session.last["card_id"])
                    logger.debug("RWKV alternating order: %s", session.last)
            except Exception as exc:
                # No stale-score choices. Disable for this run, leave the native
                # scheduler in control, and make the fallback visible.
                fail(str(exc))
        return original(reviewer)
    return wrapped


def fail(message):
    global enabled, failure
    enabled = False
    failure = message
    action.setChecked(False)
    logger.error("RWKV alternating order stopped: %s", message, exc_info=True)
    tooltip("RWKV alternating order stopped; normal order restored. " + message,
            period=10000)


def toggle(checked):
    global enabled
    if failure:
        action.setChecked(False)
        showInfo("RWKV alternating order is unavailable:\n" + failure +
                 "\n\nRestart Anki to retry after fixing the problem.")
        return
    enabled = checked
    session.reset()
    config = mw.addonManager.getConfig(__name__) or {}
    config["enabled"] = enabled
    mw.addonManager.writeConfig(__name__, config)
    tooltip("RWKV alternating order " + ("ON" if enabled else "OFF") +
            ". Applies from the next card.", period=5000)


def status():
    detail = "Enabled" if enabled else "Disabled"
    if failure:
        detail += "\nReason: " + failure
    if session.last:
        info = session.last
        detail += (f"\nLast choice: {info['mode']}"
                   f"\nR: {info['retrievability']:.1%}"
                   f"\nEligible scored reviews in queue: {info['pool_size']}")
    showInfo(detail + "\n\nAlternates lowest current R and a random scored review."
             "\nRefreshes the full active deck's scores after every answer before"
             " selecting the next card. New and learning cards keep native priority."
             "\nDeck limits, sibling burying and RWKV repeat guards still apply."
             "\nA new review session starts with lowest R. Undo restores the phase."
             "\nFiltered decks use normal order.")


action = QAction("RWKV: alternate lowest R / random", mw)
action.setCheckable(True)
action.setChecked(enabled)
action.triggered.connect(toggle)
mw.form.menuTools.addAction(action)
status_action = QAction("RWKV alternating order: status", mw)
status_action.triggered.connect(status)
mw.form.menuTools.addAction(status_action)

if failure is None:
    patch(rwkv, "reviewer_queue_order_refresh_due", force_refresh)
    patch(rwkv, "reviewer_queue_order_refresh_before_next_card", force_refresh)
    for _name in PARTIAL_REFRESH:
        patch(scoring, _name, full_refresh)
    patch(Reviewer, "_get_next_v3_card", choose_next)
    gui_hooks.reviewer_will_end.append(session.reset)
    gui_hooks.profile_did_open.append(session.reset)


def uninstall():
    """Development-only hot unload; never overwrite a later add-on's patch."""
    for obj, name, original, replacement in reversed(_patches):
        if getattr(obj, name) is replacement:
            setattr(obj, name, original)
    _patches.clear()
    for hook in (gui_hooks.reviewer_will_end, gui_hooks.profile_did_open):
        try:
            hook.remove(session.reset)
        except ValueError:
            pass
    mw.form.menuTools.removeAction(action)
    mw.form.menuTools.removeAction(status_action)
