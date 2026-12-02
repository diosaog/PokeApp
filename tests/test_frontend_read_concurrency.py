"""Independent screen reads run one after another (never together: production
2026-12-02, PostgREST's small pool) and keep their sequential meaning."""

import threading
import time
import unittest
from unittest.mock import Mock
from uuid import uuid4

from app.api.main import create_app  # noqa: F401  (initializes the read composition first)
from app.application.frontend_reads import FrontendReads, concurrently
from app.repositories.errors import NotFoundError, PersistenceError

SID, TID = str(uuid4()), str(uuid4())


class ConcurrentReadTests(unittest.TestCase):
    def test_independent_reads_run_one_by_one_in_call_order(self):
        threads, order = set(), []
        flight = {"now": 0, "peak": 0}

        def call(n):
            def run():
                threads.add(threading.get_ident())
                order.append(n)
                flight["now"] += 1
                flight["peak"] = max(flight["peak"], flight["now"])
                time.sleep(0.01)
                flight["now"] -= 1
                return n
            return run

        self.assertEqual(concurrently(*(call(n) for n in range(8))), list(range(8)))
        self.assertEqual(order, list(range(8)))
        self.assertEqual(flight["peak"], 1)
        self.assertEqual(threads, {threading.get_ident()})

    def test_reads_after_the_first_failure_do_not_run(self):
        ran = []

        def fail():
            raise NotFoundError("season")

        with self.assertRaises(NotFoundError):
            concurrently(fail, lambda: ran.append("later"))
        self.assertEqual(ran, [])

    def test_the_first_failure_in_call_order_wins_not_the_first_in_time(self):
        def fail(error, delay):
            def run():
                time.sleep(delay)
                raise error
            return run

        with self.assertRaises(NotFoundError):
            concurrently(fail(NotFoundError("season"), 0.2), fail(PersistenceError("other"), 0.0))

    def test_unknown_season_is_still_not_found_when_other_reads_fail(self):
        repo = Mock()

        def rows(table, columns, filters=None, limit=500, **kwargs):
            if table == "seasons":
                return []
            raise PersistenceError("backend down")

        repo.rows.side_effect = rows
        repo.observed_progress.side_effect = PersistenceError("backend down")
        repo.league_general.side_effect = PersistenceError("backend down")
        reads = FrontendReads(repo)
        with self.assertRaises(NotFoundError):
            reads.overview(SID, TID)
        with self.assertRaises(NotFoundError):
            reads.shop(SID, TID)
        with self.assertRaises(NotFoundError):
            reads.inventory(SID, TID)

    def test_parallel_inventory_skips_the_same_conditional_reads_as_before(self):
        from types import SimpleNamespace

        tables = []

        class Repo:
            def rows(self, table, columns, *, filters=None, **kwargs):
                tables.append(table)
                return []

            def shield_targets(self, sid, tid):
                return []

            def observed_entities_for_locks(self, sid, locks):
                tables.append("observed_entities_for_locks")
                return {}

        reads = FrontendReads(Repo())
        reads.season = lambda sid: {"current_matchday_id": None, "status": "active"}
        reads._pc = lambda sid, tid: SimpleNamespace(pokemon=[])
        result = reads.inventory(SID, TID)
        self.assertEqual(result.purchases, [])
        # No current day: no frozen teams; no purchases: no catalogue, uses,
        # training, deliveries or corrections (exactly as the sequential read).
        self.assertEqual(sorted(tables), ["purchases", "purchases"])
        tables.clear()
        reads.season = lambda sid: {"current_matchday_id": str(uuid4()), "status": "active"}
        reads.inventory(SID, TID)
        self.assertEqual(sorted(tables), ["observed_entities_for_locks", "purchases", "purchases", "team_locks"])


if __name__ == "__main__":
    unittest.main()
