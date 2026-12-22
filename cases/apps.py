from django.apps import AppConfig
from django.core.checks import Warning, register


class CasesConfig(AppConfig):
    name = "cases"

    def ready(self):
        register(check_pins_declared)


def check_pins_declared(app_configs, **kwargs):
    """Every pin in pins.toml must be claimed by some asset.

    Catches the common drift: a pin gets added, nobody wires it into an
    asset's `pins`, and from then on changing it silently produces a stale
    result with a fresh-looking fingerprint. `[execution]` is excluded on
    purpose — cost and speed, never meaning.
    """
    from cases.assets import ASSETS
    from cases.pins import load_pins

    pins = load_pins()
    declared = {p for a in ASSETS.values() for p in a.pins}
    actual = {
        f"{section}.{key}"
        for section in ("refs", "containers", "thresholds")
        for key in pins.get(section, {})
    }
    return [
        Warning(
            f"pin {p!r} is in pins.toml but declared by no asset — "
            "changing it will not invalidate anything",
            id="cases.W001",
        )
        for p in sorted(actual - declared)
    ]
