"""Run with Python 3.13 against the installed fork; uses disposable collections."""
import importlib.util
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
from runtime import load_fork
load_fork()
from anki.collection import Collection
from anki.cards import Card
from anki import scheduler_pb2

spec = importlib.util.spec_from_file_location("engine", ROOT / "engine.py")
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.col = Collection(str(Path(self.temp.name) / "collection.anki2"))
        config = self.col.decks.config_dict_for_deck_id(1)
        config.update(reviewOrder=7, rwkvReviewInstantOrderEnabled=True)
        config["new"]["perDay"] = 0
        self.col.decks.update_config(config)
        self.cards = [self.add_card(str(n)) for n in range(6)]
        self.scores = {cid: 0.1 + n * 0.1 for n, cid in enumerate(self.cards)}
        self.set_scores(self.scores)

    def tearDown(self):
        self.col.close()
        self.temp.cleanup()

    def add_card(self, text, deck=1, queue=2):
        note = self.col.new_note(self.col.models.by_name("Basic"))
        note["Front"] = text
        self.col.add_note(note, deck)
        card = note.cards()[0]
        card.type = 2 if queue != 0 else 0
        card.queue = queue
        card.due = self.col.sched.today
        card.ivl = 10
        card.reps = 5
        self.col.update_card(card)
        return card.id

    def set_scores(self, scores):
        self.col._backend.set_rwkv_review_queue_scores(
            deck_id=1, scores=[scheduler_pb2.RwkvReviewQueueScoresRequest.Score(
                card_id=cid, retrievability=r) for cid, r in scores.items()])

    def answer(self, rating=3):
        queued = self.col.sched.get_queued_cards()
        card = Card(self.col, backend_card=queued.cards[0].card)
        card.start_timer()
        states = queued.cards[0].states
        answer = self.col.sched.build_answer(card=card, states=states,
                    rating=rating)
        self.col.sched.answer_card(answer)
        return card.id

    def test_random_promotes_real_queue_and_answer_undo_work(self):
        class Last:
            def choice(self, items):
                return items[-1]
        result = engine.select_and_promote(self.col, self.scores, "random", Last())
        self.assertEqual(result["card_id"], self.cards[-1])
        self.assertEqual(self.answer(), self.cards[-1])
        self.assertEqual(self.col.db.scalar("select cid from revlog"), self.cards[-1])
        self.col.undo()
        self.assertEqual(self.col.db.scalar("select count(*) from revlog"), 0)

    def test_updated_global_scores_change_lowest_and_eligibility(self):
        first = engine.select_and_promote(self.col, self.scores, "lowest R")
        self.assertEqual(first["card_id"], self.cards[0])
        self.answer()
        # All remaining cards get new scores; previously highest becomes lowest.
        updated = dict(zip(self.cards, [0.99, 0.98, 0.7, 0.6, 0.5, 0.01]))
        self.set_scores(updated)
        result = engine.select_and_promote(self.col, updated, "lowest R")
        self.assertEqual(result["card_id"], self.cards[-1])
        self.assertLess(result["pool_size"], 6)
        self.assertEqual(self.answer(), self.cards[-1])

    def test_session_phase_and_undo_redo(self):
        session = engine.Session()
        self.assertEqual(session.mode(self.col, 1), "lowest R")
        chosen = engine.select_and_promote(self.col, self.scores, "lowest R")
        session.record(self.col, chosen["card_id"])
        self.assertEqual(self.answer(), chosen["card_id"])
        self.assertEqual(session.mode(self.col, 1), "random")
        self.col.undo()
        self.assertEqual(session.mode(self.col, 1), "lowest R")
        self.col.redo()
        self.assertEqual(session.mode(self.col, 1), "random")
        session.reset()
        self.assertEqual(session.mode(self.col, 1), "lowest R")

    def test_relearning_card_in_the_review_queue_advances_phase(self):
        card = self.col.get_card(self.cards[0])
        card.type = 3  # relearning, but queued as a review, as the fork does
        self.col.update_card(card)
        session = engine.Session()
        session.mode(self.col, 1)
        chosen = engine.select_and_promote(self.col, self.scores, "lowest R")
        self.assertEqual(chosen["card_id"], self.cards[0])
        session.record(self.col, chosen["card_id"])
        self.answer()
        self.assertEqual(self.col.db.scalar("select type from revlog"), 2)
        self.assertEqual(session.mode(self.col, 1), "random")

    def test_answers_to_cards_not_chosen_do_not_advance_phase(self):
        session = engine.Session()
        session.mode(self.col, 1)
        session.record(self.col, self.cards[1])
        self.col.db.execute("insert into revlog values (1, ?, 0, 3, 1, 1, 2500, 0, 0)", self.cards[0])
        self.assertEqual(session.mode(self.col, 1), "lowest R")

    def test_suspended_buried_and_other_deck_excluded(self):
        for cid, queue in zip(self.cards[:2], [-1, -2]):
            card = self.col.get_card(cid)
            card.queue = queue
            self.col.update_card(card)
        other = self.col.decks.id("Other")
        excluded = self.add_card("other", deck=other)
        self.scores[excluded] = 0.001
        self.set_scores(self.scores)
        for n in range(20):
            result = engine.select_and_promote(self.col, self.scores, "random", random.Random(n))
            self.assertIn(result["card_id"], self.cards[2:])

    def test_review_limit_respected(self):
        config = self.col.decks.config_dict_for_deck_id(1)
        config["rev"]["perDay"] = 2
        self.col.decks.update_config(config)
        self.set_scores(self.scores)
        result = engine.select_and_promote(self.col, self.scores, "random", random.Random(0))
        self.assertEqual(result["pool_size"], 2)
        self.answer()
        self.set_scores(self.scores)
        result = engine.select_and_promote(self.col, self.scores, "lowest R")
        self.assertEqual(result["pool_size"], 1)
        self.answer()
        self.assertFalse(self.col.sched.get_queued_cards().cards)

    def test_learning_priority(self):
        cid = self.cards[-1]
        card = self.col.get_card(cid)
        card.type, card.queue, card.due = 1, 1, 1
        card.left = 1001
        self.col.update_card(card)
        self.set_scores(self.scores)
        self.assertEqual(self.col.sched.get_queued_cards().cards[0].card.id, cid)
        self.assertIsNone(engine.select_and_promote(self.col, self.scores, "random"))

    def test_sibling_burying_survives_random_promotion(self):
        note = self.col.new_note(self.col.models.by_name("Basic (and reversed card)"))
        note["Front"], note["Back"] = "sibling front", "sibling back"
        self.col.add_note(note, 1)
        siblings = note.cards()
        for card in siblings:
            card.type, card.queue, card.due, card.ivl, card.reps = 2, 2, self.col.sched.today, 10, 5
            self.col.update_card(card)
            self.scores[card.id] = .7
        config = self.col.decks.config_dict_for_deck_id(1)
        config["rev"]["bury"] = True
        self.col.decks.update_config(config)
        self.set_scores(self.scores)
        class PickSibling:
            def choice(self, items):
                return next(cid for cid in items if cid in [c.id for c in siblings])
        result = engine.select_and_promote(self.col, self.scores, "random", PickSibling())
        queued = self.col.sched.get_queued_cards_without_states(fetch_limit=100)
        self.assertEqual(sum(item.card.note_id == note.id for item in queued.cards), 1)
        self.assertEqual(self.answer(), result["card_id"])
        other = next(card.id for card in siblings if card.id != result["card_id"])
        self.assertLess(self.col.get_card(other).queue, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
