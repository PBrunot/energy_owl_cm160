"""Optional power factor: hourly statistics, ledger correction and live energy."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util

from custom_components.energy_owl import EnergyOwlData
from custom_components.energy_owl.const import (
    CONF_ENABLE_HISTORICAL,
    CONF_POWER_FACTOR_STATISTIC,
    CONF_VOLTAGE,
)
from custom_components.energy_owl.diagnostics import async_get_config_entry_diagnostics
from custom_components.energy_owl.energy import EnergyInterval, LiveEnergyIntegrator
from custom_components.energy_owl.energy_sensor import OwlEnergySensor
from custom_components.energy_owl.power_factor import (
    PowerFactorSource,
    PowerFactorStatisticError,
    normalize_power_factor,
)
from custom_components.energy_owl.statistics import EnergyLedger, OwlStatisticsImporter

T0 = datetime(2026, 11, 1, 10, tzinfo=UTC)
HOUR = timedelta(hours=1)
SUBMIT = "custom_components.energy_owl.statistics.async_add_external_statistics"


def _ledger(*hour_kwh):
    """Ledger with one historical minute per hour holding the given apparent kWh."""
    ledger = EnergyLedger()
    for index, kwh in enumerate(hour_kwh):
        start = T0 + index * HOUR
        ledger.add(
            EnergyInterval(start, start + timedelta(minutes=1), kwh * 60000),
            historical=True,
        )
    return ledger


def _sums(ledger):
    return [row["sum"] for row in ledger.statistics()]


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (0.85, None, 0.85),
        ("0.9", "", 0.9),
        (92, "%", 0.92),
        (-0.8, None, 0.8),  # leading/lagging sign: magnitude only
        (1.0, None, 1.0),
        (0, None, None),
        (1.2, None, None),
        (85, None, None),  # percent value without a percent unit
        (float("nan"), None, None),
        ("unknown", None, None),
        (None, None, None),
        (0.9, "W", None),
    ],
)
def test_normalize_power_factor(value, unit, expected):
    assert normalize_power_factor(value, unit) == expected


def test_ledger_applies_hourly_power_factor_and_carries_last_known():
    ledger = _ledger(1.0, 1.0, 1.0, 1.0)
    assert _sums(ledger) == pytest.approx([1, 2, 3, 4])  # no source: apparent
    ledger.set_power_factor_source("test:pf")
    # Hour 0 precedes any known value (unity); hour 3 has no value yet (late data).
    ledger.update_power_factors({T0 + HOUR: 0.8, T0 + 2 * HOUR: 0.5})
    assert _sums(ledger) == pytest.approx([1, 1.8, 2.3, 2.8])


def test_power_factor_known_only_for_hour_without_energy_is_carried():
    ledger = _ledger(1.0, 0.0, 1.0)
    ledger.minutes.pop((T0 + HOUR).isoformat())
    ledger.update_power_factors({T0 + HOUR: 0.5})
    assert _sums(ledger) == pytest.approx([1, 1.5])


def test_late_and_revised_power_factor_corrects_later_sums():
    ledger = _ledger(1.0, 1.0, 1.0)
    ledger.set_power_factor_source("test:pf")
    assert ledger.update_power_factors({T0: 0.9})
    assert _sums(ledger) == pytest.approx([0.9, 1.8, 2.7])
    assert not ledger.update_power_factors({T0: 0.9})
    assert ledger.update_power_factors({T0 + HOUR: 0.7, T0: 0.8})
    assert _sums(ledger) == pytest.approx([0.8, 1.5, 2.2])


def test_changing_or_removing_source_forgets_power_factors():
    ledger = _ledger(1.0, 1.0)
    ledger.set_power_factor_source("test:pf")
    ledger.update_power_factors({T0: 0.5})
    assert not ledger.set_power_factor_source("test:pf")
    assert ledger.set_power_factor_source("test:other")
    assert _sums(ledger) == pytest.approx([1, 2])
    ledger.update_power_factors({T0: 0.5})
    assert ledger.set_power_factor_source(None)
    assert _sums(ledger) == pytest.approx([1, 2])


def test_legacy_ledger_without_power_factors_is_unchanged():
    ledger = _ledger(1.0, 2.0)
    legacy = deepcopy(ledger.data)
    del legacy["power_factors"], legacy["power_factor_source"]
    restored = EnergyLedger(legacy)
    assert restored.statistics() == ledger.statistics()
    assert restored.data["power_factors"] == {}
    assert restored.data["power_factor_source"] is None


def test_archived_hours_are_corrected_and_survive_restart():
    ledger = _ledger(1.0, 1.0)
    ledger.compact(T0 + timedelta(days=40))
    assert ledger.minutes == {}
    ledger.update_power_factors({T0: 0.5})
    restored = EnergyLedger(deepcopy(ledger.data))
    assert _sums(restored) == pytest.approx([0.5, 1.0])
    assert restored.first_hour() == T0


def test_live_integrator_scales_by_power_factor():
    live = LiveEnergyIntegrator()
    t = dt_util.utcnow()
    live.sample(2, 230, t, now=t, power_factor=0.5)
    interval = live.sample(
        2, 230, t + timedelta(seconds=30), now=t + timedelta(seconds=30),
        power_factor=0.5,
    )
    assert interval.power_w == pytest.approx(230)


def _source(hourly=None, side_effect=None):
    source = MagicMock(spec=PowerFactorSource)
    source.statistic_id = "test:pf"
    source.async_hourly = AsyncMock(return_value=hourly or {}, side_effect=side_effect)
    return source


def _importer(hass, entry, coordinator, source, minutes):
    coordinator.historical_sync_generation = 1
    coordinator.historical_data_complete = True
    coordinator.get_historical_data = AsyncMock(
        return_value=[
            {"timestamp": start, "current": 2.0} for start in minutes
        ]
    )
    importer = OwlStatisticsImporter(hass, entry, coordinator, source)
    importer._store.async_load = AsyncMock(return_value=None)
    importer._store.async_save = AsyncMock()
    return importer


async def test_importer_corrects_history_and_rechecks_late_values(
    hass, mock_config_entry, mock_coordinator
):
    now = dt_util.utcnow().replace(minute=30, second=0, microsecond=0)
    first, second = now - 3 * HOUR, now - 2 * HOUR
    first_hour = first.replace(minute=0)
    source = _source({first_hour: 0.5})
    importer = _importer(
        hass, mock_config_entry, mock_coordinator, source, [first, second]
    )
    minute_kwh = 0.46 / 60
    with patch(SUBMIT) as submit:
        await importer._import(1)
        # Full backfill from the first ledger hour on the first check.
        source.async_hourly.assert_awaited_once_with(first_hour)
        assert [row["sum"] for row in submit.call_args.args[2]] == pytest.approx(
            [minute_kwh * 0.5, minute_kwh]  # second hour reuses the last known
        )
        # Within an hour, no new query; after it, the late hour is corrected.
        await importer._import(1)
        assert source.async_hourly.await_count == 1
        source.async_hourly.return_value = {first_hour: 0.5, first_hour + HOUR: 0.8}
        later = dt_util.utcnow() + HOUR
        with patch.object(dt_util, "utcnow", return_value=later):
            await importer._import(1)
        assert source.async_hourly.await_args.args[0] == first_hour
        assert submit.call_args.args[2][-1]["sum"] == pytest.approx(minute_kwh * 1.3)
    assert importer.diagnostics_snapshot()["power_factor_hours"] == 2
    assert importer._store.async_save.await_args.args[0]["power_factor_source"] == (
        "test:pf"
    )
    await importer.async_close()


async def test_importer_keeps_last_values_when_statistic_fails(
    hass, mock_config_entry, mock_coordinator
):
    now = dt_util.utcnow().replace(minute=30, second=0, microsecond=0)
    start = now - 3 * HOUR
    source = _source(side_effect=RuntimeError("recorder down"))
    importer = _importer(hass, mock_config_entry, mock_coordinator, source, [start])
    with patch(SUBMIT) as submit:
        await importer._import(1)
    assert submit.call_args.args[2][-1]["sum"] == pytest.approx(0.46 / 60)
    assert importer.is_processing_complete()
    await importer.async_close()


async def test_removed_source_republishes_apparent_energy(
    hass, mock_config_entry, mock_coordinator
):
    now = dt_util.utcnow().replace(minute=30, second=0, microsecond=0)
    start = now - 3 * HOUR
    importer = _importer(
        hass, mock_config_entry, mock_coordinator,
        _source({start.replace(minute=0): 0.5}), [start],
    )
    with patch(SUBMIT):
        await importer._import(1)
    saved = deepcopy(importer._store.async_save.await_args.args[0])
    await importer.async_close()

    restored = _importer(hass, mock_config_entry, mock_coordinator, None, [start])
    restored._store.async_load = AsyncMock(return_value=saved)
    with patch(SUBMIT) as submit:
        await restored._import(1)
    assert submit.call_args.args[2][-1]["sum"] == pytest.approx(0.46 / 60)
    assert restored._store.async_save.await_args.args[0]["power_factors"] == {}
    await restored.async_close()


async def _setup_recorder(hass, tmp_path):
    from homeassistant.helpers.recorder import async_initialize_recorder
    from homeassistant.setup import async_setup_component

    async_initialize_recorder(hass)
    assert await async_setup_component(
        hass,
        "recorder",
        {"recorder": {"db_url": f"sqlite:///{tmp_path / 'pf.db'}", "auto_purge": False}},
    )
    await hass.async_block_till_done()
    await hass.async_start()


async def _import_statistic(hass, statistic_id, unit, rows, *, mean=True):
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import (
        async_add_external_statistics,
    )
    from pytest_homeassistant_custom_component.components.recorder.common import (
        async_recorder_block_till_done,
    )

    async_add_external_statistics(
        hass,
        {
            "mean_type": StatisticMeanType.ARITHMETIC if mean else StatisticMeanType.NONE,
            "has_sum": not mean,
            "name": None,
            "source": "test",
            "statistic_id": statistic_id,
            "unit_class": None,
            "unit_of_measurement": unit,
        },
        rows,
    )
    await async_recorder_block_till_done(hass)


async def test_real_recorder_hourly_means_and_latest(hass, tmp_path):
    await _setup_recorder(hass, tmp_path)
    await _import_statistic(
        hass,
        "test:pf",
        "%",
        [
            {"start": T0, "mean": 80, "min": 80, "max": 80},
            {"start": T0 + HOUR, "mean": 150, "min": 150, "max": 150},  # invalid
            {"start": T0 + 2 * HOUR, "mean": 90, "min": 90, "max": 90},
        ],
    )
    source = PowerFactorSource(hass, "test:pf")
    assert source.value == 1.0
    assert await source.async_hourly(T0) == {T0: 0.8, T0 + 2 * HOUR: 0.9}
    fresh = PowerFactorSource(hass, "test:pf")
    await fresh.async_refresh_latest()
    assert (fresh.latest, fresh.latest_start) == (0.9, T0 + 2 * HOUR)


async def test_real_recorder_rejects_unusable_statistics(hass, tmp_path):
    await _setup_recorder(hass, tmp_path)
    await _import_statistic(
        hass, "test:watts", "W", [{"start": T0, "mean": 5, "min": 5, "max": 5}]
    )
    await _import_statistic(
        hass, "test:sum", None, [{"start": T0, "sum": 1}], mean=False
    )
    for statistic_id, reason in (
        ("test:missing", "not_found"),
        ("test:sum", "not_found"),
        ("test:watts", "invalid"),
    ):
        with pytest.raises(PowerFactorStatisticError) as err:
            await PowerFactorSource(hass, statistic_id).async_unit()
        assert err.value.reason == reason
    missing = PowerFactorSource(hass, "test:missing")
    await missing.async_refresh_latest()  # never raises
    assert missing.value == 1.0


async def _options(hass, entry, statistic_id, unit_side_effect=None):
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    with patch.object(
        PowerFactorSource, "async_unit", AsyncMock(side_effect=unit_side_effect)
    ) as unit:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                CONF_ENABLE_HISTORICAL: True,
                CONF_VOLTAGE: 230.0,
                CONF_POWER_FACTOR_STATISTIC: statistic_id,
            },
        )
    return result, unit


async def test_options_flow_saves_valid_power_factor_statistic(hass, mock_config_entry):
    result, unit = await _options(hass, mock_config_entry, "octopus:a_1_power_factor")
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_POWER_FACTOR_STATISTIC] == "octopus:a_1_power_factor"
    unit.assert_awaited_once()


async def test_options_flow_drops_empty_power_factor_statistic(hass, mock_config_entry):
    result, unit = await _options(hass, mock_config_entry, "")
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert CONF_POWER_FACTOR_STATISTIC not in result["data"]
    unit.assert_not_awaited()


@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        (PowerFactorStatisticError("x", "not_found"), "power_factor_not_found"),
        (PowerFactorStatisticError("x", "invalid"), "power_factor_invalid"),
        (KeyError("recorder"), "power_factor_not_found"),
    ],
)
async def test_options_flow_rejects_unusable_power_factor_statistic(
    hass, mock_config_entry, side_effect, error
):
    result, _ = await _options(hass, mock_config_entry, "test:pf", side_effect)
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_POWER_FACTOR_STATISTIC: error}


async def test_live_energy_uses_last_known_power_factor_not_power(
    hass, mock_coordinator, mock_config_entry
):
    from custom_components.energy_owl.power_sensor import OwlPowerSensor

    source = PowerFactorSource(hass, "test:pf")
    mock_config_entry.runtime_data = EnergyOwlData(mock_coordinator, power_factor=source)
    sensor = OwlEnergySensor(mock_coordinator, mock_config_entry)
    sensor.hass = hass
    assert sensor.extra_state_attributes["power_factor_used"] == 1.0
    source.latest = 0.5
    t = dt_util.utcnow()
    data = mock_coordinator.data
    data.update(current=2, sample_timestamp=t, connected=True)
    with (
        patch.object(sensor, "async_write_ha_state"),
        patch.object(dt_util, "utcnow", return_value=t),
    ):
        sensor._handle_coordinator_update()
        data["sample_timestamp"] = t + timedelta(seconds=30)
        with patch.object(dt_util, "utcnow", return_value=t + timedelta(seconds=30)):
            sensor._handle_coordinator_update()
    assert sensor._total_kwh == pytest.approx(230 * 30 / 3600000)
    assert sensor.extra_state_attributes["power_factor_used"] == 0.5
    power = OwlPowerSensor(mock_coordinator, mock_config_entry)
    power.hass = hass
    assert power.native_value == pytest.approx(460)  # power stays apparent


async def test_diagnostics_report_power_factor_without_statistic_id(
    hass, mock_config_entry, mock_coordinator
):
    mock_coordinator.diagnostics_snapshot.return_value = {}
    source = PowerFactorSource(hass, "octopus:a_1234_power_factor")
    source.latest, source.latest_start = 0.85, T0
    mock_config_entry.runtime_data = EnergyOwlData(mock_coordinator, power_factor=source)
    with patch(
        "custom_components.energy_owl.diagnostics.version", return_value="1"
    ):
        data = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    assert data["power_factor"] == {
        "configured": True,
        "last_known": 0.85,
        "last_known_hour": T0.isoformat(),
        "value_used": 0.85,
    }
    assert "a_1234" not in str(data)


async def test_setup_survives_missing_power_factor_statistic(hass, mock_config_entry):
    """Setup refreshes the last known value without requiring the Recorder."""
    source = PowerFactorSource(hass, "test:pf")
    with patch(
        "custom_components.energy_owl.power_factor.get_instance",
        side_effect=KeyError("recorder"),
    ):
        await source.async_refresh_latest()
    assert source.value == 1.0

