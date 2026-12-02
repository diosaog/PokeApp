"""Approved 72-hour roulette catalog and its public odds.

The database draws every spin (migration 096) with the server's
cryptographically strong generator and stores this exact catalog. Python only
mirrors it to validate what the database returns and to present the odds; it
never chooses a reward, grants a credit or reads a browser clock.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from app.domain.weekly_roulette import (
    BASIS_POINTS, TIERS, Reward, RewardReference, RouletteError, Tier, TierConfiguration, identifier,
)

CONFIGURATION_ID = "7c1f3a52-96d4-4b8e-a0f5-2d6e8b9c4a17"
CADENCE_HOURS = 72
COIN_AMOUNTS = ("2", "4", "6", "8")
PURCHASE_CODES = frozenset((
    "bayas_ruleta", "gemas_elementales", "hierba_blanca", "lupa", "periscopio",
    "objeto_potenciador_tipo", "boton_escape", "tarjeta_roja", "banda_focus",
    "globo_helio", "toxisfera", "llamasfera", "fosil", "captura_extra", "restos",
    "vidasfera", "capsula_habilidad", "menta_naturaleza", "chapa_plateada",
    "panuelo_elegido", "gafas_elegidas", "cinta_elegida",
))


def is_roulette_gift_purchase(purchase):
    """Recognize a canonical DB row already protected by the draw-proof guard.

    This is a read projection only, never authorization of a client object.
    Every reservation independently re-verifies the immutable draw in SQL.
    """
    if not isinstance(purchase, Mapping) or purchase.get("acquisition_type") != "reward":
        return False
    metadata = purchase.get("metadata")
    if not isinstance(metadata, Mapping):
        return False
    try:
        identifier(metadata.get("roulette_draw_id"))
        return True
    except RouletteError:
        return False


def _reference_valid(reference):
    namespace, key = reference.namespace, reference.key
    return ((namespace == "purchase" and key in PURCHASE_CODES)
            or (namespace == "coins" and key in COIN_AMOUNTS)
            or (namespace == "egg" and key == "random")
            or (namespace == "spins" and key == "2"))


def _invalid():
    raise RouletteError("ROULETTE_INVALID_CONFIGURATION")


@dataclass(frozen=True)
class RouletteCatalog:
    id: str
    tiers: tuple[TierConfiguration, ...]

    def __post_init__(self):
        identifier(self.id)
        if (type(self.tiers) is not tuple or not all(isinstance(t, TierConfiguration) for t in self.tiers)
                or tuple(t.tier for t in self.tiers) != TIERS
                or sum(t.weight for t in self.tiers) != BASIS_POINTS):
            _invalid()
        if any(sum(r.weight for r in t.rewards) != t.weight for t in self.tiers):
            _invalid()
        ids = [r.id for t in self.tiers for r in t.rewards]
        if len(set(ids)) != len(ids):
            _invalid()
        if any(not _reference_valid(r.reference) for t in self.tiers for r in t.rewards):
            _invalid()
        # A bonus spin can never be the only prize of its tier.
        if any(all(r.reference.namespace == "spins" for r in t.rewards) for t in self.tiers):
            _invalid()

    def payload(self):
        return {"schema_version": 1, "id": self.id, "tiers": [
            {"tier": str(t.tier), "weight": t.weight, "rewards": [r.payload() for r in t.rewards]}
            for t in self.tiers]}

    @classmethod
    def parse(cls, raw):
        try:
            if (not isinstance(raw, Mapping) or set(raw) != {"schema_version", "id", "tiers"}
                    or type(raw["schema_version"]) is not int or raw["schema_version"] != 1
                    or type(raw["tiers"]) is not list):
                _invalid()
            tiers = []
            for row in raw["tiers"]:
                if not isinstance(row, Mapping) or set(row) != {"tier", "weight", "rewards"}:
                    _invalid()
                rewards = []
                for reward in row["rewards"]:
                    if set(reward) not in ({"id", "name", "weight", "reference"},
                                           {"id", "name", "weight", "reference", "icon"}):
                        _invalid()
                    if not isinstance(reward["reference"], Mapping) or set(reward["reference"]) != {"namespace", "key"}:
                        _invalid()
                    if "icon" in reward and reward["icon"] is None:
                        _invalid()
                    rewards.append(Reward(reward["id"], reward["name"], reward["weight"],
                                          RewardReference(**reward["reference"]), reward.get("icon")))
                tiers.append(TierConfiguration(Tier(row["tier"]), row["weight"], tuple(rewards)))
            return cls(raw["id"], tuple(tiers))
        except RouletteError:
            raise
        except (ValueError, KeyError, TypeError, AttributeError):
            _invalid()

    def public(self):
        """Odds per reward in basis points of a whole spin.

        A bonus spin (from «2 tiradas extra») keeps each tier's probability but
        cannot win more bonus spins: that weight is shared by the rest of its tier.
        """
        result = []
        for tier in self.tiers:
            bonus_total = sum(r.weight for r in tier.rewards if r.reference.namespace != "spins")
            for reward in tier.rewards:
                bonus = (Fraction(0) if reward.reference.namespace == "spins"
                         else Fraction(tier.weight * reward.weight, bonus_total))
                result.append({**reward.public(tier.tier), "base_probability_bp": reward.weight,
                               "bonus_probability_bp": float(bonus)})
        return result


def _reward(id, name, weight, namespace, key, icon=None):
    if isinstance(icon, int):
        icon = f"visuals/v1/items/{icon}.png"
    return Reward(id, name, weight, RewardReference(namespace, key), icon)


# Owner decisions of 2026-12-01/02: 50 % común, 35 % raro, 12 % épico, 3 %
# legendario; every weight below is in basis points of a whole spin.
DEFAULT_CATALOG = RouletteCatalog(CONFIGURATION_ID, (
    TierConfiguration(Tier.COMMON, 5000, (
        _reward("common.coins", "Saco de 2 monedas", 3500, "coins", "2"),
        _reward("common.berry-voucher", "Vale Bayas", 1500, "purchase", "bayas_ruleta", 158),
    )),
    TierConfiguration(Tier.RARE, 3500, (
        _reward("rare.coins", "Saco de 4 monedas", 650, "coins", "4"),
        _reward("rare.gem-voucher", "Vale Gema Elemental", 600, "purchase", "gemas_elementales", 548),
        _reward("rare.white-herb", "Hierba Blanca", 500, "purchase", "hierba_blanca", 214),
        _reward("rare.wide-lens", "Lupa", 400, "purchase", "lupa", 265),
        _reward("rare.scope-lens", "Periscopio", 300, "purchase", "periscopio", 232),
        _reward("rare.type-booster-voucher", "Vale Potenciador de Tipo", 650, "purchase",
                "objeto_potenciador_tipo", 251),
        _reward("rare.eject-button", "Botón Escape", 200, "purchase", "boton_escape", 547),
        _reward("rare.red-card", "Tarjeta Roja", 200, "purchase", "tarjeta_roja", 542),
    )),
    TierConfiguration(Tier.EPIC, 1200, (
        _reward("epic.coins", "Saco de 6 monedas", 360, "coins", "6"),
        _reward("epic.focus-sash", "Banda Focus", 150, "purchase", "banda_focus", 275),
        _reward("epic.air-balloon", "Globo Helio", 100, "purchase", "globo_helio", 541),
        _reward("epic.toxic-orb", "Toxisfera", 60, "purchase", "toxisfera", 272),
        _reward("epic.flame-orb", "Llamasfera", 60, "purchase", "llamasfera", 273),
        _reward("epic.egg", "Huevo misterioso", 150, "egg", "random", "visuals/v1/pokemon/egg.png"),
        _reward("epic.fossil-voucher", "Vale Fósil", 100, "purchase", "fosil", "visuals/v1/shop/fosil.png"),
        _reward("epic.extra-spins", "Vale de 2 tiradas extra", 100, "spins", "2"),
        _reward("epic.extra-capture", "Captura Extra", 120, "purchase", "captura_extra",
                "visuals/v1/shop/captura-extra.png"),
    )),
    TierConfiguration(Tier.LEGENDARY, 300, (
        _reward("legendary.coins", "Saco de 8 monedas", 60, "coins", "8"),
        _reward("legendary.leftovers", "Restos", 40, "purchase", "restos", 234),
        _reward("legendary.life-orb", "Vidasfera", 20, "purchase", "vidasfera", 270),
        _reward("legendary.ability-capsule", "Cápsula Habilidad", 40, "purchase", "capsula_habilidad", 645),
        _reward("legendary.mint", "Menta de Naturaleza", 30, "purchase", "menta_naturaleza",
                "visuals/v1/shop/menta.svg"),
        _reward("legendary.silver-cap", "Chapa Plateada", 20, "purchase", "chapa_plateada",
                "visuals/v1/shop/bottle-cap.png"),
        _reward("legendary.choice-scarf", "Pañuelo Elegido", 30, "purchase", "panuelo_elegido", 287),
        _reward("legendary.choice-specs", "Gafas Elegidas", 30, "purchase", "gafas_elegidas", 297),
        _reward("legendary.choice-band", "Cinta Elegida", 30, "purchase", "cinta_elegida", 220),
    )),
))
