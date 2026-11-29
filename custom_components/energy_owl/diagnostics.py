"""Diagnostics support for Energy OWL."""

from importlib.metadata import version
from typing import Any

from homeassistant.core import HomeAssistant

from . import EnergyOwlConfigEntry


def _dependency_versions() -> dict[str, str]:
    """Read the installed dependency versions."""
    return {name: version(name) for name in ("owlsensor", "serialx")}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EnergyOwlConfigEntry
) -> dict[str, Any]:
    """Return public coordinator and importer snapshots."""
    return {
        "config_entry": {"title": entry.title, "version": entry.version,
                         "port": entry.data["port"]},
        "dependencies": await hass.async_add_executor_job(_dependency_versions),
        "coordinator": entry.runtime_data.coordinator.diagnostics_snapshot(),
        "import": (entry.runtime_data.importer.diagnostics_snapshot()
                   if entry.runtime_data.importer else {"enabled": False}),
        # The statistic ID can embed a utility account number; it is not exposed.
        "power_factor": _power_factor_snapshot(entry),
    }


def _power_factor_snapshot(entry: EnergyOwlConfigEntry) -> dict[str, Any]:
    source = entry.runtime_data.power_factor
    if source is None:
        return {"configured": False}
    return {
        "configured": True,
        "last_known": source.latest,
        "last_known_hour": source.latest_start.isoformat() if source.latest_start else None,
        "value_used": source.value,
    }
