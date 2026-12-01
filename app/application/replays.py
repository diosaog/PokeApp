"""Completed replay attachments never mutate results, Team Locks or points."""

from hashlib import sha256
import json
import secrets

from app.domain.battle_replay import ReplayRejected, parse_replay_html


class Replays:
    def __init__(self, repository):
        self.repo = repository

    @staticmethod
    def expose(row):
        return {key: row.get(key) for key in ("id", "match_id", "filename", "player_a", "player_b", "winner",
                                             "uploaded_at", "revision", "can_edit")} | {
            "watch_url": f"/v1/replays/{row['watch_token']}/watch"}

    def listing(self, sid, tid):
        data = self.repo.execute("list", season_id=sid, actor_trainer_id=tid)
        return {"season_id": sid, "items": [self.expose(row) for row in data["items"]]}

    def preview(self, sid, mid, tid, filename, html):
        self.repo.execute("access", season_id=sid, match_id=mid, actor_trainer_id=tid)
        self.filename(filename)
        return parse_replay_html(html).metadata()

    def replace(self, sid, mid, tid, filename, html, expected_revision, operation_key):
        self.repo.execute("access", season_id=sid, match_id=mid, actor_trainer_id=tid)
        filename = self.filename(filename)
        replay = parse_replay_html(html)
        content = dict(filename=filename, battle_log=replay.log, **replay.metadata(), expected_revision=expected_revision)
        digest = sha256(json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        row = self.repo.execute("put", season_id=sid, match_id=mid, actor_trainer_id=tid,
            operation_key=operation_key, request_sha256=digest, watch_token=secrets.token_hex(32), **content)
        return self.expose(row)

    def watch(self, token):
        return self.repo.execute("watch", watch_token=token)

    @staticmethod
    def filename(value):
        value = value.strip()
        if (not value.lower().endswith((".html", ".htm")) or not 1 <= len(value) <= 200
            or any(c in value for c in "/\\") or not value.isprintable()):
            raise ReplayRejected("REPLAY_INVALID_FILENAME")
        return value
