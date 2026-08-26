import math

from eos.const import FittingModuleState
from service.market import Market


_BOMBS = {
    "em": (27920, "Purifier"),
    "thermal": (27916, "Nemesis"),
    "kinetic": (27912, "Manticore"),
    "explosive": (27918, "Hound"),
}
_ENVIRONMENT_EFFECTS = frozenset((
    "Class 6 Red Giant Effects", "Class 5 Red Giant Effects", "Class 4 Red Giant Effects",
    "Class 3 Red Giant Effects", "Class 2 Red Giant Effects", "Class 1 Red Giant Effects",
))


def getBombingStats(fit):
    """Return the values displayed by the built-in bombing panel."""
    market = Market.getInstance()
    environment_modifier = 1.0
    for effect in fit.projectedModules:
        if effect.state == FittingModuleState.ONLINE and effect.fullName in _ENVIRONMENT_EFFECTS:
            environment_modifier *= effect.item.attributes["smartbombDamageMultiplier"].value

    ship = fit.ship
    signature = ship.getModifiedItemAttr("signatureRadius")
    hp = {
        "hull": ship.getModifiedItemAttr("hp"),
        "armor": ship.getModifiedItemAttr("armorHP"),
        "shield": ship.getModifiedItemAttr("shieldCapacity"),
    }
    result = {}
    for damage_type, (type_id, _bomber) in _BOMBS.items():
        title = damage_type.capitalize()
        ehp = (hp["hull"] / ship.getModifiedItemAttr("{}DamageResonance".format(damage_type)) +
               hp["armor"] / ship.getModifiedItemAttr("armor{}DamageResonance".format(title)) +
               hp["shield"] / ship.getModifiedItemAttr("shield{}DamageResonance".format(title)))
        bomb = market.getItem(type_id)
        base_damage = sum(bomb.attributes["{}Damage".format(name)].value
                          for name in ("em", "thermal", "kinetic", "explosive"))
        application = min(bomb.attributes["signatureRadius"].value, signature) / bomb.attributes["signatureRadius"].value
        for covert_level in range(6):
            damage = base_damage * (1 + 0.05 * covert_level) * environment_modifier * application
            result[(damage_type, covert_level)] = math.ceil((ehp / damage) * 10) / 10
    return result


def getBombInfo(damage_type):
    type_id, bomber = _BOMBS[damage_type]
    return Market.getInstance().getItem(type_id), bomber

