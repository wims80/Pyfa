from copy import deepcopy


def clone_fit_for_experiment(source):
    """Build a complete transient local-fit copy without touching saved data.

    Fit.__deepcopy__ also copies projection relationships and can flush the
    saved-data session. Experiments intentionally copy only local fitting inputs
    and detach the new mapped objects before calculating.
    """
    from eos.saveddata.fit import Fit
    from sqlalchemy.orm import object_session

    clone = Fit(deepcopy(source.ship), "{} experiment".format(source.name))
    copied_entities = []
    try:
        clone.character = deepcopy(source.character)
        for attribute in ("alphaCloneID", "secStatus"):
            if hasattr(source.character, attribute):
                setattr(clone.character, attribute, getattr(source.character, attribute))
        for implant in getattr(source.character, "implants", ()):
            copied = deepcopy(implant)
            clone.character.implants.append(copied)
            copied_entities.append(copied)
        clone.mode = deepcopy(source.mode)
        clone.damagePattern = deepcopy(source.damagePattern)
        clone.targetProfile = deepcopy(source.targetProfile) if source.targetProfile is not None else None
        clone.implantLocation = source.implantLocation
        clone.systemSecurity = source.systemSecurity
        clone.pilotSecurity = source.pilotSecurity
        clone.factorReload = source.factorReload
        clone.ignoreRestrictions = source.ignoreRestrictions

        for collection_name in ("modules", "drones", "fighters", "cargo", "implants", "boosters"):
            target = getattr(clone, collection_name)
            for original in getattr(source, collection_name):
                entity = deepcopy(original)
                target.append(entity)
                if hasattr(entity, "owner"):
                    entity.owner = clone
                copied_entities.append(entity)
    finally:
        # Assigning a persistent character can put the transient clone in the
        # scoped session through SQLAlchemy's back-reference cascade. Expunge
        # only objects created above; persistent source objects stay attached.
        for entity in (clone,) + tuple(copied_entities):
            session = object_session(entity)
            if session is not None:
                session.expunge(entity)

    return clone
