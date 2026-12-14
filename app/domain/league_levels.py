"""ChampionsLocke battle levels from the current X/Y rulebook.

The matchday caps are export presentation rules, not save or progression
restrictions. The challenge caps decide the level of the Launcher's «Caja 4».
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


def box_level_target(game: str | None, badges: int | None) -> int | None:
    if game not in {"X", "Y"} or type(badges) is not int or not 0 <= badges <= 8:
        return None
    return NEXT_CHALLENGE_LEVELS[badges] - BOX_LEVEL_MARGIN
