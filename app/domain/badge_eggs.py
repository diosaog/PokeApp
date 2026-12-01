"""Frozen species pool for badge eggs; drawing is exclusively server-owned.

Each eligible base species has exactly one entry. Evolution families use the
pinned Gen7 graph, including babies and branches, rather than dex-number bands.
"""
from collections.abc import Iterable
from functools import lru_cache

from app.domain.pokemon_evolutions import EVOLUTIONS

CATALOG_VERSION = "badge-eggs/1;catalog/2024-11-11"
MAX_SPECIES = {"X": 721, "Y": 721, "OR": 721, "AS": 721,
               "SN": 802, "MN": 802, "US": 807, "UM": 807}
# Legendary, sublegendary and mythical, as classified in pinned SpeciesCategory.
FORBIDDEN_SPECIES = frozenset((
    144,145,146,150,151,243,244,245,249,250,251,
    377,378,379,380,381,382,383,384,385,386,
    480,481,482,483,484,485,486,487,488,489,490,491,492,493,
    494,638,639,640,641,642,643,644,645,646,647,648,649,
    716,717,718,719,720,721,772,773,785,786,787,788,
    789,790,791,792,800,801,802,807,
))


@lru_cache(maxsize=807)
def evolution_family(species: int) -> frozenset[int]:
    if type(species) is not int or not 1 <= species <= 807:
        raise ValueError("invalid_badge_egg_species")
    family, pending = set(), [species]
    while pending:
        current = pending.pop()
        if current in family:
            continue
        family.add(current)
        pending.extend(EVOLUTIONS.get(current, ()))
        pending.extend(parent for parent, children in EVOLUTIONS.items() if current in children)
    return frozenset(family)


def eligible_pool(game: str, excluded_species: Iterable[int] = ()) -> tuple[int, ...]:
    """Uniform-draw candidates, excluding every family ever owned/reserved.

    Ditto and Unown are intentional single-stage custom eggs. Regional and
    special forms never create extra entries or extra odds for a family.
    """
    if game not in MAX_SPECIES:
        raise ValueError("unsupported_badge_egg_game")
    excluded = set(FORBIDDEN_SPECIES)
    for species in excluded_species:
        excluded.update(evolution_family(species))
    evolved = {child for children in EVOLUTIONS.values() for child in children}
    return tuple(species for species in range(1, MAX_SPECIES[game] + 1)
                 if species not in excluded and species not in evolved)
