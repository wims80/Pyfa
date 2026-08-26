SCRIPT_METADATA = {
    "id": "org.pyfa.simple-comparison",
    "name": "Simple DPS Summary",
    "version": "1.0.0",
    "description": "A minimal loose-file scripting example.",
}


def run(pyfa):
    def render(context):
        fit = context.active_fit
        if fit is None:
            return pyfa.ui.text("No active fit")
        return pyfa.ui.stat("Total DPS", fit.read("fit.dps.total"), "DPS", icon="turret")

    return pyfa.ui.window(render=render, title="Script DPS")
