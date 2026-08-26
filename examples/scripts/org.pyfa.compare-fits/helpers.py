def cost_per_dps(price, dps):
    if price is None or dps is None or dps == 0:
        return None
    return price / dps


def fit_options(fits):
    return tuple((fit.id, "{} ({})".format(fit.name, fit.id)) for fit in fits)

