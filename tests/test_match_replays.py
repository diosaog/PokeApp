"""Downloaded replay parsing, isolated viewer output and bounded API intake."""

import json
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.config import APIConfig
from app.api.dependencies import ApiContainer
from app.api.main import create_app
from app.api.models import AuthenticatedPrincipal
from app.api.security import require_enabled_principal
from app.application.replays import Replays
from app.domain.battle_replay import MAX_HTML_BYTES, ReplayRejected, parse_replay_html, replay_viewer, viewer_headers
from app.repositories.supabase.season_admin import SeasonAdminRejected


LOG = "\n".join(("|gen|7", "|gametype|doubles", "|player|p1|Iker|1|", "|player|p2|Samu|2|",
    "|teamsize|p1|6", "|teamsize|p2|6", "|start", "|switch|p1a: Farfetch'd|Farfetch'd, L50|100/100",
    "|switch|p2a: Snorlax|Snorlax, L50|100/100", "|turn|1", "|move|p1a: Farfetch'd|Slash|p2a: Snorlax",
    "|-damage|p2a: Snorlax|0 fnt", "|faint|p2a: Snorlax", "|win|Iker"))


def downloaded(log=LOG):
    # This is the official download's data container and slash escaping. No
    # uploaded script/style/link/image outside it may reach the stored replay.
    return ('<!doctype html><html><body><script>window.UPLOADED_SCRIPT=true</script>'
            '<img src="https://untrusted.invalid/tracker">'
            '<script type="text/plain" class="battle-log-data">'
            + log.replace("/", "\\/") + '</script></body></html>')


class ReplayParserTests(unittest.TestCase):
    def test_completed_official_download_unescapes_health_slashes_and_discards_document(self):
        replay = parse_replay_html(downloaded())
        self.assertEqual(dict(player_a="Iker", player_b="Samu", winner="Iker", turns=1), replay.metadata())
        self.assertIn("100/100", replay.log)
        self.assertNotIn("\\/", replay.log)
        self.assertNotIn("UPLOADED_SCRIPT", replay.log)
        self.assertNotIn("untrusted.invalid", replay.log)

    def test_tied_completed_battle_and_zero_turn_forfeit_are_supported(self):
        self.assertIsNone(parse_replay_html(downloaded(LOG.replace("|win|Iker", "|tie"))).winner)
        result = parse_replay_html(downloaded("|player|p1|Iker|\n|player|p2|Samu|\n|teampreview\n|win|Samu"))
        self.assertEqual((0, "Samu"), (result.turns, result.winner))

    def test_player_departures_after_a_win_or_tie_keep_battle_identity(self):
        for terminal in ("|win|Iker", "|tie"):
            with self.subTest(terminal=terminal):
                battle = LOG.replace("|win|Iker", terminal)
                replay = parse_replay_html(downloaded(
                    battle + "\n|l|Iker\n|player|p1|\n|l|Samu\n|player|p2|\n|player|p1|"))
                self.assertEqual(("Iker", "Samu", "Iker" if terminal == "|win|Iker" else None, 1),
                    (replay.player_a, replay.player_b, replay.winner, replay.turns))
                self.assertEqual(battle + "\n", replay.log)

    def test_known_player_may_leave_and_rejoin_during_the_battle(self):
        battle = LOG.replace("|turn|1", "|player|p1|\n|player|p1|Iker|1|\n|turn|1")
        replay = parse_replay_html(downloaded(battle))
        self.assertEqual(("Iker", "Samu", "Iker", 1),
            (replay.player_a, replay.player_b, replay.winner, replay.turns))
        self.assertNotIn("\n|player|p1|\n", replay.log)
        self.assertIn("|player|p1|Iker|1|", replay.log)

    def test_departures_do_not_allow_missing_or_changed_identities_or_late_actions(self):
        for battle in (
            "|player|p1|\n" + LOG,
            LOG.replace("|player|p2|Samu|2|", "|player|p2|"),
            LOG + "\n|player|p3|",
            LOG + "\n|player|p1|   ",
            LOG + "\n|player|p1||1|",
            LOG + "\n|player|p1|Other|1|",
            LOG + "\n|player|p1|\n|turn|2",
            LOG + "\n|player|p1|\n|move|p1a: Farfetch'd|Slash|p2a: Snorlax",
            LOG.replace("|win|Iker", "|player|p1|"),
        ):
            with self.subTest(battle=battle), self.assertRaises(ReplayRejected):
                parse_replay_html(downloaded(battle))

    def test_chat_and_rich_html_messages_are_removed_from_protocol(self):
        raw = LOG.replace("|turn|1", "|raw|<img src=x onerror=alert(1)>\n|c|Spectator|private chat\n|turn|1")
        result = parse_replay_html(downloaded(raw))
        self.assertNotIn("onerror", result.log)
        self.assertNotIn("private chat", result.log)

    def test_incomplete_ambiguous_malformed_or_unsupported_uploads_are_refused(self):
        for html in ("<p>Not a replay</p>", downloaded()+downloaded(), downloaded(LOG.rsplit("|win|",1)[0]),
                     downloaded(LOG.replace("|win|Iker", "|win|Other")),
                     downloaded(LOG.replace("|player|p2|Samu", "|player|p3|Samu")),
                     downloaded(LOG+"\n|turn|2"), downloaded(LOG.replace("|turn|1", "|turn|²")),
                     downloaded(LOG.replace("|turn|1", "|turn|2")),
                     downloaded(LOG.replace("|player|p1|Iker", "|player|p1|<img onerror=alert(1)>")),
                     downloaded().replace('type="text/plain"', 'type="text/javascript"'),
                     downloaded(LOG+"\x00")):
            with self.subTest(html=html[:40]), self.assertRaises(ReplayRejected):
                parse_replay_html(html)

    def test_utf8_byte_limit_is_checked_before_html_parsing(self):
        with self.assertRaises(ReplayRejected) as error:
            parse_replay_html("é"*(MAX_HTML_BYTES//2+1))
        self.assertEqual("REPLAY_TOO_LARGE", error.exception.code)

    def test_reconstructed_viewer_has_no_uploaded_markup_or_closing_script_escape(self):
        html = replay_viewer("|message|</script><script>alert(1)</script>", '<img src=x onerror="x">', "Samu", "fixture-nonce")
        self.assertEqual(2, html.count("</script>"))
        self.assertIn("<\\/script>", html)
        self.assertIn("&lt;img", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn('src="https://play.pokemonshowdown.com/js/replay-embed.js"', html)
        self.assertIn('<base href="https://play.pokemonshowdown.com/fx/">', html)
        headers = viewer_headers("fixture-nonce")
        self.assertEqual("no-referrer", headers["Referrer-Policy"])
        self.assertEqual("no-store", headers["Cache-Control"])
        scripts = headers["Content-Security-Policy"].split("script-src ")[1].split(";")[0]
        self.assertNotIn("unsafe-inline", scripts)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])


class ReplayServiceTests(unittest.TestCase):
    def setUp(self):
        self.repo = Mock()
        self.sid, self.mid, self.tid, self.key = [str(uuid4()) for _ in range(4)]
        self.row = dict(id=str(uuid4()), match_id=self.mid, filename="battle.html", player_a="Iker", player_b="Samu",
            winner="Iker", uploaded_at="2026-12-01T10:00:00Z", revision=1, watch_token="a"*64, can_edit=True)
        self.repo.execute.return_value = self.row
        self.service = Replays(self.repo)

    def test_only_canonical_log_is_persisted_and_token_never_enters_request_hash(self):
        first = self.service.replace(self.sid, self.mid, self.tid, "battle.html", downloaded(), 0, self.key)
        call = self.repo.execute.call_args.kwargs
        self.assertNotIn("html", call)
        self.assertNotIn("UPLOADED_SCRIPT", call["battle_log"])
        self.assertEqual(64, len(call["watch_token"]))
        self.assertEqual(f"/v1/replays/{'a'*64}/watch", first["watch_url"])
        first_hash, first_token = call["request_sha256"], call["watch_token"]
        self.service.replace(self.sid, self.mid, self.tid, "battle.html", downloaded(), 0, self.key)
        next_call = self.repo.execute.call_args.kwargs
        self.assertEqual(first_hash, next_call["request_sha256"])
        self.assertNotEqual(first_token, next_call["watch_token"])
        self.assertNotIn("watch_token", first)
        self.assertNotIn("battle_log", first)

    def test_preview_checks_permission_and_stores_nothing(self):
        self.assertEqual("Iker", self.service.preview(self.sid, self.mid, self.tid, "battle.html", downloaded())["winner"])
        self.assertEqual(["access"], [call.args[0] for call in self.repo.execute.call_args_list])
        self.repo.execute.side_effect = SeasonAdminRejected("REPLAY_CONTENDER_REQUIRED", 403)
        with self.assertRaises(SeasonAdminRejected):
            self.service.preview(self.sid, self.mid, self.tid, "battle.html", downloaded())

    def test_non_html_or_path_filename_is_refused(self):
        for filename in ("battle.sav", "../battle.html", "a\\battle.htm", "bad\nname.html"):
            with self.subTest(filename=filename), self.assertRaises(ReplayRejected):
                self.service.replace(self.sid, self.mid, self.tid, filename, downloaded(), 0, self.key)


class ReplayApiTests(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        self.sid, self.mid, self.tid = [str(uuid4()) for _ in range(3)]
        self.app = create_app(container=ApiContainer(replay_service=self.service), config=APIConfig())
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.base = f"/v1/seasons/{self.sid}/matches/{self.mid}/replay"
        self.payload = dict(filename="battle.html", html=downloaded(), expected_revision=0)
        self.service.preview.return_value = dict(player_a="Iker", player_b="Samu", winner="Iker", turns=1)

    def login(self):
        self.app.dependency_overrides[require_enabled_principal] = lambda: AuthenticatedPrincipal(
            self.tid, "Iker", False, True)

    def test_mutation_requires_auth_and_current_uuid_idempotency_key(self):
        self.assertEqual(401, self.client.put(self.base, json=self.payload).status_code)
        self.login()
        self.assertEqual(422, self.client.put(self.base, json=self.payload).status_code)
        self.assertEqual(422, self.client.put(self.base, json=self.payload, headers={"Idempotency-Key":"bad"}).status_code)
        self.service.replace.assert_not_called()

    def test_body_limit_and_invalid_json_fail_without_service_or_input_echo(self):
        self.login()
        with patch("app.api.routes.replays.MAX_JSON_BYTES", 128):
            result = self.client.post(self.base+"/preview", content=b'{"secret":"'+b"X"*200+b'"}',
                headers={"Content-Type":"application/json"})
        self.assertEqual(413, result.status_code)
        self.assertNotIn("XXXXXXXX", result.text)
        self.service.preview.assert_not_called()
        self.assertEqual(422, self.client.post(self.base+"/preview", content=b"{invalid secret",
            headers={"Content-Type":"application/json"}).status_code)

    def test_preview_and_revision_conflict_have_explicit_contract(self):
        self.login()
        result = self.client.post(self.base+"/preview", json={k:v for k,v in self.payload.items() if k!='expected_revision'})
        self.assertEqual((200, "Iker"), (result.status_code, result.json()["winner"]))
        self.service.replace.side_effect = SeasonAdminRejected("REPLAY_REVISION_CONFLICT",409)
        result = self.client.put(self.base, json=self.payload, headers={"Idempotency-Key":str(uuid4())})
        self.assertEqual((409, "REPLAY_REVISION_CONFLICT"), (result.status_code, result.json()["detail"]["code"]))

    def test_unlisted_viewer_needs_no_auth_and_never_uses_uploaded_html(self):
        self.service.watch.return_value = dict(battle_log=LOG, player_a="Iker", player_b="Samu")
        result = self.client.get(f"/v1/replays/{'b'*64}/watch")
        self.assertEqual(200, result.status_code)
        self.assertIn("battle-log-data", result.text)
        self.assertNotIn("UPLOADED_SCRIPT", result.text)
        self.assertEqual("no-referrer", result.headers["Referrer-Policy"])
        self.assertEqual("no-store", result.headers["Cache-Control"])
        self.assertEqual(404, self.client.get("/v1/replays/not-a-token/watch").status_code)
        self.service.watch.side_effect = SeasonAdminRejected("REPLAY_NOT_FOUND",404)
        self.assertEqual(404, self.client.get(f"/v1/replays/{'b'*64}/watch").status_code)


if __name__ == "__main__":
    unittest.main()
