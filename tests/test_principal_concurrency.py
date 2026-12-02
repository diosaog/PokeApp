"""The trainer lookup and the session guard run together after the token is
verified, without changing which outcome decides a request."""

import threading
import unittest

from fastapi.testclient import TestClient

from app.api.dependencies import ApiContainer
from app.api.main import create_app
from app.auth.errors import AuthBackendError, InvalidSessionError
from test_api_phase8b import (
    AUTH_USER_ID,
    FakePinAuthBridge,
    FakePrincipalRepository,
    FakeSessionRefresher,
    FakeTokenVerifier,
)

HEADERS = {"Authorization": "Bearer synthetic-access"}


class Lookup(FakePrincipalRepository):
    def __init__(self, barrier=None, fail=None, missing=False):
        super().__init__()
        self.barrier, self.fail, self.missing = barrier, fail, missing

    def find_by_auth_user_id(self, auth_user_id):
        if self.barrier is not None:
            self.barrier.wait(timeout=5)
        if self.fail is not None:
            raise self.fail
        found = super().find_by_auth_user_id(auth_user_id)
        return None if self.missing else found


class Guard:
    def __init__(self, barrier=None, allowed=True):
        self.barrier, self.allowed = barrier, allowed
        self.calls = []

    def valid_session(self, uid, token):
        self.calls.append((uid, token))
        if self.barrier is not None:
            self.barrier.wait(timeout=5)
        if isinstance(self.allowed, Exception):
            raise self.allowed
        return self.allowed

    def throttle(self, *args):
        pass


def client(repo, guard, verifier=None):
    return TestClient(
        create_app(
            container=ApiContainer(
                auth_bridge=FakePinAuthBridge(),
                session_refresher=FakeSessionRefresher(),
                token_verifier=verifier or FakeTokenVerifier(),
                principal_repository=repo,
                trainer_repository=repo,
                account_service=guard,
            )
        )
    )


class PrincipalConcurrencyTests(unittest.TestCase):
    def test_lookup_and_guard_overlap(self):
        # Both calls wait on the same two-party barrier: sequential calls would
        # time out (BrokenBarrierError) instead of meeting.
        barrier = threading.Barrier(2)
        guard = Guard(barrier)
        with client(Lookup(barrier), guard) as api:
            response = api.get("/v1/me", headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(guard.calls, [(AUTH_USER_ID, "synthetic-access")])

    def test_unverified_token_never_reaches_lookup_or_guard(self):
        repo, guard = Lookup(), Guard()
        verifier = FakeTokenVerifier(fail=InvalidSessionError())
        with client(repo, guard, verifier) as api:
            self.assertEqual(api.get("/v1/me", headers=HEADERS).status_code, 401)
        self.assertEqual(repo.calls, [])
        self.assertEqual(guard.calls, [])

    def test_lookup_outcome_decides_before_the_guard(self):
        cases = (
            # lookup outage → 503 even when the guard would deny or fail
            (Lookup(fail=AuthBackendError("synthetic")), Guard(allowed=False), 503),
            (Lookup(fail=AuthBackendError("synthetic")), Guard(allowed=AuthBackendError("x")), 503),
            # unknown trainer → 401 even when the guard is down
            (Lookup(missing=True), Guard(allowed=AuthBackendError("x")), 401),
            # then the guard: revoked → 401, outage → 503, allowed → 200
            (Lookup(), Guard(allowed=False), 401),
            (Lookup(), Guard(allowed=AuthBackendError("x")), 503),
            (Lookup(), Guard(allowed=True), 200),
        )
        for repo, guard, status in cases:
            with self.subTest(status=status), client(repo, guard) as api:
                self.assertEqual(api.get("/v1/me", headers=HEADERS).status_code, status)

    def test_without_account_service_only_the_lookup_runs(self):
        with client(Lookup(), None) as api:
            self.assertEqual(api.get("/v1/me", headers=HEADERS).status_code, 200)


if __name__ == "__main__":
    unittest.main()
