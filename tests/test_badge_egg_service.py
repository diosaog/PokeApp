"""Server-selected draws, source CAS and bounded authenticated byte intake."""
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.config import APIConfig
from app.api.dependencies import ApiContainer
from app.api.main import create_app
from app.api.models import AuthenticatedPrincipal
from app.api.security import require_enabled_principal
from app.application.badge_eggs import BadgeEggRewards
from app.domain.badge_eggs import CATALOG_VERSION
from app.repositories.supabase.season_admin import SeasonAdminRejected
from app.save_parser.writer import NativeWriteError

SOURCE, OUTPUT = b"trusted canonical egg source", b"verified egg output"
SID, TID, RID, REV, SAVE, OP = (str(uuid4()) for _ in range(6))


def pending():
    return dict(reward_id=RID, season_id=SID, trainer_id=TID, threshold=2, status="PENDING", operation_id=None,
        source_sha256=None, identity_revision_id=None, save_file_id=None, spec=None, intent=None, output_sha256=None,
        claim_released=False, created_at="2026-12-01T00:00:00Z", reserved_at=None, completed_at=None, blocked_reason=None)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.row = pending()
        self.operations = {}
        self.context = dict(save=dict(id=SAVE, sha256=sha256(SOURCE).hexdigest()), revision=dict(id=REV),
            player=dict(dead_box_number=7), payload=dict(game="Y"), history_species=[25], prior_draws=[],
            context_hash="c" * 64, registration={"head": {}, "entities": []})
        self.repo = Mock()
        self.repo.read_source.return_value = SOURCE
        self.repo.execute.side_effect = self.execute
        self.native = Mock()
        self.native.egg_reward_capacity.return_value = dict(game="Y", trainer_key="d" * 64,
            source_sha256=sha256(SOURCE).hexdigest(), box_index=5, slot_index=0, can_insert=True)
        self.native.prepare.return_value = SimpleNamespace(output=OUTPUT, semantic_diff={"kind": "grant_badge_egg"})
        self.parser = Mock(version="reader/test")
        self.service = BadgeEggRewards(self.repo, self.parser, self.native)
        registration_patch = patch("app.application.save_ingestion.badge_egg_registration", return_value={"storage_key": "trusted/result"})
        self.preflight = registration_patch.start()
        self.addCleanup(registration_patch.stop)
        self.body = dict(operation_id=OP, source_sha256=sha256(SOURCE).hexdigest(), identity_revision_id=REV)

    def execute(self, action, sid, tid, **v):
        self.assertEqual((SID, TID), (sid, tid))
        if action == "context":
            return deepcopy(self.context)
        if action == "list":
            return dict(season_id=SID, trainer_id=TID, source_sha256=self.context["save"]["sha256"],
                identity_revision_id=REV, items=[deepcopy(self.row)])
        if action == "load":
            if v.get("operation_id"):
                if v["operation_id"] not in self.operations:
                    raise SeasonAdminRejected("EGG_REWARD_OPERATION_NOT_FOUND", 404)
                return deepcopy(self.operations[v["operation_id"]])
            return deepcopy(self.row)
        if action == "reserve":
            self.row.update(status="RESERVED", operation_id=v["operation_id"], source_sha256=v["source_sha256"],
                identity_revision_id=v["identity_revision_id"], save_file_id=v["save_file_id"], intent=v["intent"],
                spec=v["spec"], reserved_at="2026-12-01T00:01:00Z")
            self.operations[v["operation_id"]] = deepcopy(self.row)
            return deepcopy(self.row)
        if action == "release":
            old = self.operations[v["operation_id"]]
            old.update(status="PENDING", claim_released=True)
            self.row = pending() | {"spec": old["spec"]}
            return deepcopy(old)
        if action == "complete":
            self.row.update(status="COMPLETED", output_sha256=v["output_sha256"], completed_at="2026-12-01T00:02:00Z")
            self.operations[v["operation_id"]] = deepcopy(self.row)
            return deepcopy(self.row)
        raise AssertionError(action)

    def test_server_chooses_uniform_pool_entry_and_seed_once_with_no_client_plan(self):
        with (patch("app.application.badge_eggs.secrets.randbelow", return_value=0) as draw,
              patch("app.application.badge_eggs.secrets.token_hex", return_value="1" * 64) as seed):
            first = self.service.claim(SID, TID, RID, self.body)
            again = self.service.claim(SID, TID, RID, self.body)
        self.assertEqual(first, again)
        draw.assert_called_once()
        seed.assert_called_once_with(32)
        self.assertGreater(draw.call_args.args[0], 1)
        self.assertEqual(first["spec"]["catalog_version"], CATALOG_VERSION)
        self.assertNotEqual(first["spec"]["species_id"], 172)  # Pikachu family already owned
        self.assertEqual(first["intent"]["mutation"]["kind"], "grant_badge_egg")

    def test_claim_never_mutates_or_draws_before_exact_latest_source_and_revision_match(self):
        for field in ("source_sha256", "identity_revision_id"):
            with self.subTest(field=field), patch("app.application.badge_eggs.secrets.randbelow") as draw:
                body = self.body | {field: "0" * 64 if field == "source_sha256" else str(uuid4())}
                with self.assertRaises(SeasonAdminRejected) as caught:
                    self.service.claim(SID, TID, RID, body)
                self.assertEqual(caught.exception.code, "EGG_REWARD_SOURCE_CHANGED")
                draw.assert_not_called()
                self.native.egg_reward_capacity.assert_not_called()
        self.assertTrue(all(call.args[0] != "reserve" for call in self.repo.execute.call_args_list))

    def test_prospective_identity_collision_is_rejected_before_claim_or_intent_is_issued(self):
        self.preflight.side_effect = SeasonAdminRejected("EGG_REWARD_VERIFICATION_REQUIRED", 409)
        with self.assertRaises(SeasonAdminRejected):
            self.service.claim(SID, TID, RID, self.body)
        self.assertIsNone(self.row["spec"])
        self.assertTrue(all(call.args[0] != "reserve" for call in self.repo.execute.call_args_list))

    def test_box6_full_or_designated_dead_box_keeps_reward_undrawn_and_pending(self):
        self.context["player"]["dead_box_number"] = 6
        with self.assertRaises(SeasonAdminRejected) as caught:
            self.service.claim(SID, TID, RID, self.body)
        self.assertEqual(caught.exception.code, "EGG_REWARD_BOX6_IS_DEAD_BOX")
        self.native.egg_reward_capacity.assert_not_called()
        self.assertEqual(self.service.listing(SID, TID)["items"][0]["blocked_reason"], "EGG_REWARD_BOX6_IS_DEAD_BOX")
        self.context["player"]["dead_box_number"] = 7
        self.native.egg_reward_capacity.return_value["can_insert"] = False
        with self.assertRaises(SeasonAdminRejected) as caught:
            self.service.claim(SID, TID, RID, self.body)
        self.assertEqual(caught.exception.code, "EGG_REWARD_BOX_FULL")
        self.assertEqual(self.row["status"], "PENDING")
        self.assertIsNone(self.row["spec"])

    def test_release_and_new_claim_preserve_the_exact_individual_and_original_pool_hash(self):
        first = self.service.claim(SID, TID, RID, self.body)
        released = self.service.release(SID, TID, RID, OP)
        self.assertTrue(released["claim_released"])
        with patch("app.application.badge_eggs.secrets.randbelow") as draw:
            again = self.service.claim(SID, TID, RID, self.body | {"operation_id": str(uuid4())})
        draw.assert_not_called()
        self.assertEqual(first["spec"], again["spec"])

    def test_a_persisted_draw_whose_family_was_obtained_later_is_blocked_without_reroll(self):
        first = self.service.claim(SID, TID, RID, self.body)
        self.service.release(SID, TID, RID, OP)
        self.context["history_species"].append(first["spec"]["species_id"])
        with patch("app.application.badge_eggs.secrets.randbelow") as draw, self.assertRaises(SeasonAdminRejected) as caught:
            self.service.claim(SID, TID, RID, self.body | {"operation_id": str(uuid4())})
        self.assertEqual(caught.exception.code, "EGG_REWARD_DRAW_FAMILY_OWNED")
        draw.assert_not_called()
        self.assertEqual(self.service.listing(SID, TID)["items"][0]["blocked_reason"], "EGG_REWARD_DRAW_FAMILY_OWNED")

    def test_a_parallel_draw_context_change_reloads_and_reserves_only_the_new_pool(self):
        execute = self.repo.execute.side_effect
        attempts = 0

        def race(action, sid, tid, **values):
            nonlocal attempts
            if action == "reserve":
                attempts += 1
                if attempts == 1:
                    self.context["prior_draws"].append({"reward_id": str(uuid4()), "spec": values["spec"]})
                    raise SeasonAdminRejected("EGG_REWARD_DRAW_CONTEXT_CHANGED", 409)
            return execute(action, sid, tid, **values)

        self.repo.execute.side_effect = race
        result = self.service.claim(SID, TID, RID, self.body)
        self.assertEqual(attempts, 2)
        self.assertNotEqual(result["spec"]["species_id"], self.context["prior_draws"][0]["spec"]["species_id"])

    def test_complete_recreates_from_server_source_and_spec_then_ingests_proof(self):
        reserved = self.service.claim(SID, TID, RID, self.body)
        self.repo.reset_mock()
        registration = {"storage_key": "trusted/result", "sha256": sha256(OUTPUT).hexdigest()}
        with patch("app.application.save_ingestion.badge_egg_registration", return_value=registration) as register:
            result = self.service.complete(SID, TID, RID, OP, OUTPUT)
        self.native.verify.assert_called_once()
        source, output, intent, prepared = self.native.verify.call_args.args
        self.assertEqual((SOURCE, OUTPUT), (source, output))
        self.assertEqual(intent.to_payload(), reserved["intent"])
        self.assertEqual(register.call_args.args[6:], (self.context["registration"], RID, reserved["spec"]))
        self.repo.store_raw.assert_called_once_with("trusted/result", OUTPUT, sha256(OUTPUT).hexdigest())
        self.assertEqual(result["status"], "COMPLETED")
        self.native.verify.reset_mock()
        self.assertEqual(result, self.service.complete(SID, TID, RID, OP, OUTPUT))
        self.native.verify.assert_not_called()

    def test_completion_cannot_replace_a_newer_official_source(self):
        self.service.claim(SID, TID, RID, self.body)
        self.context["save"]["id"] = str(uuid4())
        with self.assertRaises(SeasonAdminRejected) as caught:
            self.service.complete(SID, TID, RID, OP, OUTPUT)
        self.assertEqual(caught.exception.code, "EGG_REWARD_SOURCE_CHANGED")
        self.native.verify.assert_not_called()
        self.repo.store_raw.assert_not_called()

    def test_native_verification_failure_never_commits_a_client_claimed_result(self):
        self.service.claim(SID, TID, RID, self.body)
        self.native.verify.side_effect = NativeWriteError("UNEXPECTED_DIFF")
        with self.assertRaises(NativeWriteError):
            self.service.complete(SID, TID, RID, OP, b"untrusted changed save")
        self.repo.store_raw.assert_not_called()
        self.assertEqual(self.row["status"], "RESERVED")
        self.assertTrue(all(call.args[0] != "complete" for call in self.repo.execute.call_args_list))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        self.app = create_app(container=ApiContainer(badge_egg_service=self.service), config=APIConfig(badge_eggs_enabled=True))
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.path = f"/v1/launcher/seasons/{SID}/badge-eggs/{RID}"

    def login(self):
        self.app.dependency_overrides[require_enabled_principal] = lambda: AuthenticatedPrincipal(TID, "Fixture", False, True)

    def test_routes_unmounted_by_default_and_authenticated_when_explicitly_enabled(self):
        with TestClient(create_app(container=ApiContainer(badge_egg_service=self.service), config=APIConfig())) as client:
            self.assertEqual(404, client.get(self.path).status_code)
        self.assertEqual(401, self.client.get(self.path).status_code)
        self.service.load.assert_not_called()

    def test_client_cannot_choose_species_seed_or_native_plan(self):
        self.login()
        body = dict(operation_id=OP, source_sha256="a" * 64, identity_revision_id=REV)
        for key in ("species_id", "egg_seed", "intent", "trainer_id"):
            response = self.client.put(self.path+"/claim", json=body | {key: "secret untrusted value"})
            self.assertEqual(422, response.status_code)
            self.assertNotIn("secret untrusted value", response.text)
        self.service.claim.assert_not_called()

    def test_output_is_bounded_actual_bytes_not_a_hash_or_client_semantic_claim(self):
        self.login()
        self.assertEqual(415, self.client.put(self.path+f"/complete?operation_id={OP}", json={"native_verified": True}).status_code)
        with patch("app.api.routes.badge_eggs.MAX_SAVE_BYTES", 4):
            response = self.client.put(self.path+f"/complete?operation_id={OP}", content=b"12345",
                headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(413, response.status_code)
        self.service.complete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
