r"""Extract completed Showdown protocol, never execute uploaded HTML.

Showdown's downloadReplayHTML embeds stepQueue in script.battle-log-data and
escapes every slash as \/. Only that protocol survives the upload. The viewer
uses the official replay embed loader with a newly constructed document.
"""

from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
import re

MAX_HTML_BYTES = 2 * 1024 * 1024
MAX_JSON_BYTES = 6 * MAX_HTML_BYTES + 4096
# Rich HTML and spectator chat are not needed to reproduce battle actions.
OMITTED = {"raw", "html", "uhtml", "uhtmlchange", "chat", "c", "c:", "pm", "j", "l", "n",
           "join", "leave", "name", "error", "bigerror", "popup", "debug", "init", "title", "request"}


class ReplayRejected(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ParsedReplay:
    log: str
    player_a: str
    player_b: str
    winner: str | None
    turns: int

    def metadata(self):
        return {key: getattr(self, key) for key in ("player_a", "player_b", "winner", "turns")}


class _Download(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.logs, self.parts, self.capturing = [], [], False

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "script":
            return
        values = dict(attrs)
        if "battle-log-data" in (values.get("class") or "").split():
            if (values.get("type") or "").lower() != "text/plain" or self.capturing:
                raise ReplayRejected("REPLAY_INVALID_DOWNLOAD")
            self.capturing, self.parts = True, []

    def handle_data(self, data):
        if self.capturing:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.capturing:
            self.logs.append("".join(self.parts))
            self.capturing = False


def parse_replay_html(html):
    if not isinstance(html, str):
        raise ReplayRejected("REPLAY_INVALID_DOWNLOAD")
    try:
        if len(html.encode("utf-8")) > MAX_HTML_BYTES:
            raise ReplayRejected("REPLAY_TOO_LARGE")
    except UnicodeError:
        raise ReplayRejected("REPLAY_INVALID_DOWNLOAD") from None
    parser = _Download()
    try:
        parser.feed(html)
        parser.close()
    except (ValueError, AssertionError, RecursionError):
        raise ReplayRejected("REPLAY_INVALID_DOWNLOAD") from None
    if parser.capturing or len(parser.logs) != 1:
        raise ReplayRejected("REPLAY_LOG_MISSING")
    raw = parser.logs[0].replace("\\/", "/").replace("\r\n", "\n").replace("\r", "\n")
    if any(ord(char) < 32 and char not in "\n\t" for char in raw):
        raise ReplayRejected("REPLAY_INVALID_LOG")
    lines, players, turns, began, terminal, winner = [], {}, 0, False, False, None
    for line in raw.split("\n"):
        if not line:
            continue
        if len(lines) >= 30000 or len(line.encode("utf-8")) > 16384 or not line.startswith("|"):
            raise ReplayRejected("REPLAY_INVALID_LOG")
        fields = line.split("|")
        command = fields[1]
        if not re.fullmatch(r"[A-Za-z0-9_:\-]*", command):
            raise ReplayRejected("REPLAY_INVALID_LOG")
        if command.lower() in OMITTED:
            continue
        if "<" in line or ">" in line:
            raise ReplayRejected("REPLAY_UNSAFE_LOG")
        if command == "player":
            if len(fields) < 4 or fields[2] not in ("p1", "p2"):
                raise ReplayRejected("REPLAY_UNSUPPORTED_FORMAT")
            # Showdown onLeave emits exactly |player|p1| (or p2), even after
            # |win|. It clears the room seat, not the battle's identity. Drop
            # this presence update so the viewer retains the known name.
            if len(fields) == 4 and fields[3] == "" and fields[2] in players:
                continue
            name = fields[3].strip()
            if not 1 <= len(name) <= 80 or not name.isprintable() or "&" in name:
                raise ReplayRejected("REPLAY_INVALID_PLAYERS")
            if fields[2] in players and players[fields[2]].casefold() != name.casefold():
                raise ReplayRejected("REPLAY_INVALID_PLAYERS")
            players[fields[2]] = name
        elif command == "gametype" and (len(fields) != 3 or fields[2] not in ("singles", "doubles")):
            raise ReplayRejected("REPLAY_UNSUPPORTED_FORMAT")
        elif command in ("start", "teampreview"):
            if terminal:
                raise ReplayRejected("REPLAY_INVALID_LOG")
            began = True
        elif command == "turn":
            if (terminal or len(fields) != 3 or not re.fullmatch(r"[1-9][0-9]{0,4}", fields[2])
                or int(fields[2]) != turns + 1):
                raise ReplayRejected("REPLAY_INVALID_LOG")
            turns += 1
        elif command in ("win", "tie"):
            if terminal or not began or set(players) != {"p1", "p2"}:
                raise ReplayRejected("REPLAY_INCOMPLETE")
            if command == "win":
                if len(fields) != 3 or fields[2].casefold() not in {p.casefold() for p in players.values()}:
                    raise ReplayRejected("REPLAY_INVALID_WINNER")
                winner = next(p for p in players.values() if p.casefold() == fields[2].casefold())
            elif len(fields) != 2:
                raise ReplayRejected("REPLAY_INVALID_LOG")
            terminal = True
        elif terminal and command in {"move", "switch", "drag", "replace", "-damage", "faint", "upkeep"}:
            raise ReplayRejected("REPLAY_INVALID_LOG")
        lines.append(line)
    if not terminal or set(players) != {"p1", "p2"}:
        raise ReplayRejected("REPLAY_INCOMPLETE")
    if players["p1"].casefold() == players["p2"].casefold():
        raise ReplayRejected("REPLAY_INVALID_PLAYERS")
    return ParsedReplay("\n".join(lines) + "\n", players["p1"], players["p2"], winner, turns)


def replay_viewer(log, player_a, player_b, nonce):
    # Match the official download escaping. HTMLParser/browser must never see
    # an uploaded closing-script tag, even when the protocol contains a slash.
    content = log.replace("/", "\\/")
    title = escape(f"{player_a} vs {player_b} · PokeApp", quote=True)
    return f'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<base href="https://play.pokemonshowdown.com/fx/">
<meta name="referrer" content="no-referrer"><title>{title}</title>
<style nonce="{nonce}">body{{margin:0;background:#f4f4f4;font-family:Arial,sans-serif}}.replay-wrapper{{max-width:1180px;margin:20px auto}}h1{{font-size:18px;margin:16px}}.replay-note{{margin:16px;color:#555}}</style>
</head><body><h1>{title}</h1><div class="wrapper replay-wrapper">
<input type="hidden" name="replayid" value="pokeapp-battle">
<div class="battle"></div><div class="battle-log"></div><div class="replay-controls"></div><div class="replay-controls-2"></div></div>
<p class="replay-note">Repetición de Pokémon Showdown · PokeApp</p>
<script nonce="{nonce}" type="text/plain" class="battle-log-data">{content}</script>
<script nonce="{nonce}" src="https://play.pokemonshowdown.com/js/replay-embed.js"></script>
</body></html>'''


def viewer_headers(nonce):
    return {
        "Content-Security-Policy": "default-src 'none'; "
            f"script-src 'nonce-{nonce}' https://play.pokemonshowdown.com; "
            "style-src 'unsafe-inline' https://play.pokemonshowdown.com; "
            "img-src data: https://play.pokemonshowdown.com https://replay.pokemonshowdown.com; "
            "font-src https://play.pokemonshowdown.com; media-src https://play.pokemonshowdown.com; "
            "connect-src https://play.pokemonshowdown.com https://replay.pokemonshowdown.com; "
            "object-src 'none'; base-uri https://play.pokemonshowdown.com/fx/; form-action 'none'; frame-ancestors 'none'",
        "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
    }
