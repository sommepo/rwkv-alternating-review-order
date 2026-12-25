"""Portable behavior tests; no Anki installation or personal data required."""
import importlib.util
from pathlib import Path
import sqlite3
from types import SimpleNamespace as Obj
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("engine", ROOT / "engine.py")
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class Database:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("create table revlog (id integer, cid integer, type integer, ease integer)")

    def scalar(self, query, *args):
        return self.db.execute(query, args).fetchone()[0]

    def all(self, query, *args):
        return self.db.execute(query, args).fetchall()


class Scheduler:
    def __init__(self, cards):
        self.cards = cards
        self.promoted = []

    def get_queued_cards_without_states(self, *, fetch_limit):
        return Obj(cards=self.cards[:fetch_limit],
                   new_count=sum(c.card.queue == 0 for c in self.cards),
                   learning_count=sum(c.card.queue == 1 for c in self.cards),
                   review_count=sum(c.card.queue == 2 for c in self.cards))

    def rebuild_queued_cards_preserving_current_card(self, cid):
        self.promoted.append(cid)
        self.cards.sort(key=lambda c: c.card.id != cid)


def card(cid, queue=2):
    return Obj(card=Obj(id=cid, queue=queue))


class EngineTests(unittest.TestCase):
    def test_selection_uses_changed_pool_and_scores(self):
        col = Obj(sched=Scheduler([card(1), card(2), card(3)]))
        result = engine.select_and_promote(col, {1: .1, 2: .4, 3: .6}, "lowest R")
        self.assertEqual(result["card_id"], 1)
        col.sched.cards = [card(2), card(3)]
        result = engine.select_and_promote(col, {2: .8, 3: .01}, "lowest R")
        self.assertEqual(result["card_id"], 3)
        self.assertEqual(result["pool_size"], 2)
        self.assertEqual(col.sched.promoted, [3])

    def test_random_only_receives_eligible_scored_reviews(self):
        col = Obj(sched=Scheduler([card(1), card(2), card(3, 0), card(4)]))
        observed = []
        rng = Obj(choice=lambda pool: observed.extend(pool) or pool[-1])
        result = engine.select_and_promote(col, {1: .2, 2: .9, 3: .1}, "random", rng)
        self.assertEqual(observed, [1, 2])
        self.assertEqual(result["card_id"], 2)
        self.assertEqual(col.sched.promoted, [2])

    def test_learning_new_and_empty_queues_keep_native_priority(self):
        for items in [[], [card(1, 0), card(2)], [card(1, 1), card(2)]]:
            with self.subTest(items=items):
                col = Obj(sched=Scheduler(items))
                self.assertIsNone(engine.select_and_promote(col, {2: .2}, "random"))
                self.assertEqual(col.sched.promoted, [])

    def test_invalid_scores_are_not_random_candidates(self):
        col = Obj(sched=Scheduler([card(n) for n in range(1, 6)]))
        observed = []
        rng = Obj(choice=lambda pool: observed.extend(pool) or pool[0])
        engine.select_and_promote(col, {1: .2, 2: float("nan"), 3: float("inf"),
                                       4: -.1, 5: 1.1}, "random", rng)
        self.assertEqual(observed, [1])

    def session(self):
        db = Database()
        self.addCleanup(db.db.close)
        return Obj(db=db), engine.Session(), db.db

    def test_phase_follows_review_logs_and_undo(self):
        col, session, db = self.session()
        self.assertEqual(session.mode(col, 1), "lowest R")
        session.record(col, 10)
        db.execute("insert into revlog values (1, 99, 0, 3)")  # a learning card
        self.assertEqual(session.mode(col, 1), "lowest R")
        db.execute("insert into revlog values (2, 10, 1, 1)")
        self.assertEqual(session.mode(col, 1), "random")
        db.execute("delete from revlog where id=2")
        self.assertEqual(session.mode(col, 1), "lowest R")
        session.record(col, 10)  # chosen again after undo
        db.execute("insert into revlog values (2, 10, 1, 1)")
        self.assertEqual(session.mode(col, 1), "random")
        self.assertEqual(session.mode(col, 2), "lowest R")

    def test_every_kind_of_chosen_review_advances_the_phase(self):
        # 1 = review, 2 = relearning card in the review queue, 3 = early review
        for kind in (1, 2, 3):
            with self.subTest(kind=kind):
                col, session, db = self.session()
                session.mode(col, 1)
                session.record(col, 10)
                db.execute("insert into revlog values (1, 10, ?, 3)", (kind,))
                self.assertEqual(session.mode(col, 1), "random")
                session.record(col, 11)
                db.execute("insert into revlog values (2, 11, ?, 3)", (kind,))
                self.assertEqual(session.mode(col, 1), "lowest R")

    def test_relearning_steps_of_a_failed_choice_count_once(self):
        col, session, db = self.session()
        session.mode(col, 1)
        session.record(col, 10)
        db.execute("insert into revlog values (1, 10, 1, 1)")
        db.execute("insert into revlog values (2, 10, 2, 3)")
        self.assertEqual(session.mode(col, 1), "random")

    def test_same_card_chosen_twice_counts_twice(self):
        col, session, db = self.session()
        session.mode(col, 1)
        for n in (1, 2):
            session.record(col, 10)
            db.execute("insert into revlog values (?, 10, 1, 1)", (n,))
        self.assertEqual(session.mode(col, 1), "lowest R")

    def test_session_reset_starts_with_lowest(self):
        col, session, db = self.session()
        session.mode(col, 1)
        session.record(col, 10)
        db.execute("insert into revlog values (1, 10, 1, 3)")
        self.assertEqual(session.mode(col, 1), "random")
        session.reset()
        self.assertEqual(session.mode(col, 1), "lowest R")


if __name__ == "__main__":
    unittest.main(verbosity=2)
