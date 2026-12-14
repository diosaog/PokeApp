"""ChampionsLocke battle levels from the current X/Y rulebook.

The matchday caps are export presentation rules, not save or progression
restrictions. The Launcher's «Caja 4» uses the lower of both caps: the next
challenge of the trainer and the League's current matchday.
Keep both aligned with ``web/src/features/normativa-content.ts``.
Other games have no configured battle-level rule here.
"""

from types import MappingProxyType


MATCHDAY_LEVEL_CAPS = MappingProxyType({1: 30, 2: 44, 3: 58, 4: 82})
# The cap of the next challenge, by badges already won: the eight leaders and,
# with all eight badges, the Elite Four.
NEXT_CHALLENGE_LEVELS = (14, 30, 38, 41, 44, 50, 58, 70, 78)
# Room left below that cap, so a Pokémon can still level up to evolve.
BOX_LEVEL_MARGIN = 3


def matchday_level_cap(game: str | None, matchday_number: int | None) -> int | None:
    if game not in {"X", "Y"} or type(matchday_number) is not int:
        return None
    return MATCHDAY_LEVEL_CAPS.get(matchday_number)


def box_level_target(game: str | None, badges: int | None, matchday_number: int | None) -> int | None:
    """Three below the next challenge, never above the League's current day.

    Seven badges during matchday 3 still mean 58 (owner rule 2026-12-14): the
    cap moves on when that day closes. No matchday: no League limits this trainer.
    """
    if game not in {"X", "Y"} or type(badges) is not int or not 0 <= badges <= 8:
        return None
    day_cap = matchday_level_cap(game, matchday_number)
    return min(NEXT_CHALLENGE_LEVELS[badges], day_cap or 100) - BOX_LEVEL_MARGIN
