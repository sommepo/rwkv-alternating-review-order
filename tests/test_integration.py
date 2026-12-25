"""Exercise patches with the installed Reviewer/RWKV modules, without a GUI."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
from runtime import load_fork
load_fork()
import aqt
import aqt.qt
import aqt.rwkv_scheduler as rwkv
from aqt.reviewer import Reviewer


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mw = MagicMock()
        cls.mw.addonManager.getConfig.return_value = {"enabled": True}
        with patch.object(aqt, "mw", cls.mw), patch.object(aqt.qt, "QAction", MagicMock()):
            spec = importlib.util.spec_from_file_location(
                "rwkv_alternating_order", ROOT / "__init__.py",
                submodule_search_locations=[str(ROOT)])
            cls.addon = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = cls.addon
            spec.loader.exec_module(cls.addon)
        assert cls.addon.failure is None, cls.addon.failure

    @classmethod
    def tearDownClass(cls):
        cls.addon.uninstall()

    def setUp(self):
        self.addon.enabled = True
        self.addon.failure = None
        self.addon.session.reset()
        self.reviewer = MagicMock()
        self.reviewer.mw.col.decks.current.return_value = {"dyn": False}
        self.reviewer.mw.col.decks.get_current_id.return_value = 1
        self.reviewer.check_timebox.return_value = False
        self.reviewer._answered_card_was_last_queued_card.return_value = False
        self.reviewer._answered_card_was_last_queued_review.return_value = False

    def test_after_every_answer_waits_for_refresh_before_next_card(self):
        with patch.object(rwkv, "reviewer_queue_order_enabled", return_value=True):
            for ease in [1, 2, 3, 4]:
                self.reviewer.reset_mock()
                Reviewer._after_answering(self.reviewer, ease)
                self.reviewer.nextCard.assert_not_called()
                self.reviewer._prepare_rwkv_queue_order_then_next_card.assert_called_once()
                self.assertTrue(self.reviewer._prepare_rwkv_queue_order_then_next_card.call_args.kwargs["show_next_card"])

    def test_partial_refresh_bypassed_only_while_active(self):
        calls = []
        wrapped = self.addon.full_refresh(lambda **kw: calls.append(kw) or "partial")
        with patch.object(rwkv, "reviewer_queue_order_enabled", return_value=True):
            self.assertIsNone(wrapped(reviewer=self.reviewer))
            self.assertEqual(calls, [])
            self.addon.enabled = False
            self.assertEqual(wrapped(reviewer=self.reviewer), "partial")
            self.assertEqual(len(calls), 1)

    def test_partial_refresh_is_replaced_where_the_fork_calls_it(self):
        try:
            from aqt.rwkv import queue_scores as called
        except ImportError:
            called = rwkv
        patched = {(obj, name) for obj, name, *_ in self.addon._patches}
        for name in self.addon.PARTIAL_REFRESH:
            self.assertIn((called, name), patched)
            with patch.object(rwkv, "reviewer_queue_order_enabled", return_value=True):
                self.assertIsNone(getattr(called, name)(reviewer=self.reviewer))

    def test_stale_scores_disable_selection_and_use_native(self):
        native = MagicMock()
        wrapped = self.addon.choose_next(native)
        with patch.object(rwkv, "reviewer_queue_order_enabled", return_value=True), \
             patch.object(rwkv, "_reviewer_backend_state_generation", return_value=123), \
             patch.object(rwkv, "_rwkv_review_queue_score_generations", {1: 122}), \
             patch.object(self.addon, "tooltip"), \
             patch.object(self.addon, "select_and_promote") as choose, \
             patch.object(self.addon.logger, "error"):
            wrapped(self.reviewer)
            choose.assert_not_called()
            native.assert_called_once_with(self.reviewer)
            self.assertFalse(self.addon.enabled)

    def test_fresh_scores_used_at_each_selection(self):
        native = MagicMock()
        wrapped = self.addon.choose_next(native)
        maps = {1: {11: .2, 12: .8}}
        with patch.object(rwkv, "reviewer_queue_order_enabled", return_value=True), \
             patch.object(rwkv, "_reviewer_backend_state_generation", return_value=123), \
             patch.object(rwkv, "_rwkv_review_queue_score_generations", {1: 123}), \
             patch.object(rwkv, "_rwkv_review_queue_score_maps", maps), \
             patch.object(self.addon, "select_and_promote", return_value=None) as choose:
            wrapped(self.reviewer)
            self.assertEqual(choose.call_args.args[1], {11: .2, 12: .8})
            maps[1] = {11: .9, 12: .1}
            wrapped(self.reviewer)
            self.assertEqual(choose.call_args.args[1], {11: .9, 12: .1})

    def test_filtered_deck_and_disabled_pass_through(self):
        native = MagicMock()
        wrapped = self.addon.choose_next(native)
        with patch.object(rwkv, "reviewer_queue_order_enabled", return_value=True), \
             patch.object(self.addon, "select_and_promote") as choose:
            self.reviewer.mw.col.decks.current.return_value = {"dyn": True}
            wrapped(self.reviewer)
            choose.assert_not_called()
            self.reviewer.mw.col.decks.current.return_value = {"dyn": False}
            self.addon.enabled = False
            wrapped(self.reviewer)
            choose.assert_not_called()
            self.assertEqual(native.call_count, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
