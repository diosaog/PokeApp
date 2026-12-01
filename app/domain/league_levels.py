"""ChampionsLocke battle levels from the current X/Y rulebook.

These are export presentation rules, not save or progression restrictions.
Keep the four stretches aligned with ``web/src/features/normativa-content.ts``.
Other games have no configured battle-level rule here.
"""

from types import MappingProxyType


MATCHDAY_LEVEL_CAPS = MappingProxyType({1: 30, 2: 44, 3: 58, 4: 82})


def matchday_level_cap(game: str | None, matchday_number: int | None) -> int | None:
    if game not in {"X", "Y"} or type(matchday_number) is not int:
        return None
    return MATCHDAY_LEVEL_CAPS.get(matchday_number)
