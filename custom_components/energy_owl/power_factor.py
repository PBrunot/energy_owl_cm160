"""Optional power factor read from hourly Home Assistant long-term statistics.

The selected statistic may belong to a live sensor (Recorder compiles its hourly
means) or be an external statistic imported later with backdated hours, as when
a utility reports consumption days after the fact. Only hourly means are used:
a sensor state that changes days late would otherwise be booked on the wrong
hours. Missing or invalid values never fail energy accounting; callers fall back
to the last known power factor, or to unity when none has ever been seen.
"""

from __future__ import annotations

import logging
from datetime import datetime
from functools import partial
from math import isfinite

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import (
    get_last_statistics,
    get_metadata,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

DEFAULT_POWER_FACTOR = 1.0
PERCENTAGE = "%"


class PowerFactorStatisticError(ValueError):
    """The selected statistic cannot supply hourly power factor means."""

    def __init__(self, message: str, reason: str) -> None:
        super().__init__(message)
        self.reason = reason  # options-flow error key suffix


def normalize_power_factor(value, unit: str | None) -> float | None:
    """Return a power factor in (0, 1], or None when the value is unusable.

    Leading and lagging power factors may be reported with a sign; only the
    magnitude scales active energy. Percent values are converted to a ratio.
    """
    if unit == PERCENTAGE:
        scale = 100.0
    elif unit in (None, ""):
        scale = 1.0
    else:
        return None
    try:
        number = abs(float(value)) / scale
    except (TypeError, ValueError):
        return None
    if not isfinite(number) or not 0 < number <= 1:
        return None
    return number


def _row_start(value) -> datetime:
    if isinstance(value, datetime):
        return dt_util.as_utc(value)
    return dt_util.utc_from_timestamp(value)


class PowerFactorSource:
    """Hourly power factor means of one Recorder statistic."""

    def __init__(self, hass: HomeAssistant, statistic_id: str) -> None:
        self.hass = hass
        self.statistic_id = statistic_id
        self.latest: float | None = None
        self.latest_start: datetime | None = None

    @property
    def value(self) -> float:
        """Last known power factor, or unity before any value is known."""
        return self.latest if self.latest is not None else DEFAULT_POWER_FACTOR

    async def _async_executor(self, func, *args, **kwargs):
        return await get_instance(self.hass).async_add_executor_job(
            partial(func, self.hass, *args, **kwargs)
        )

    async def async_unit(self) -> str | None:
        """Return the statistic unit; raise if it cannot supply power factors."""
        metadata = await self._async_executor(
            get_metadata, statistic_ids={self.statistic_id}
        )
        meta = metadata.get(self.statistic_id, (None, {}))[1]
        has_mean = meta.get("mean_type", StatisticMeanType.NONE) != StatisticMeanType.NONE
        if not (has_mean or meta.get("has_mean")):
            raise PowerFactorStatisticError(
                f"Statistic {self.statistic_id} is unknown or has no mean", "not_found"
            )
        unit = meta.get("unit_of_measurement")
        if unit not in (None, "", PERCENTAGE):
            raise PowerFactorStatisticError(
                f"Statistic {self.statistic_id} is not unitless or in %", "invalid"
            )
        return unit

    async def async_hourly(self, start: datetime) -> dict[datetime, float]:
        """Return valid hourly means from *start*, keyed by UTC hour start."""
        unit = await self.async_unit()
        rows = await self._async_executor(
            statistics_during_period,
            start,
            None,
            {self.statistic_id},
            "hour",
            None,
            {"mean"},
        )
        result = {}
        for row in rows.get(self.statistic_id, []):
            value = normalize_power_factor(row.get("mean"), unit)
            if value is not None:
                result[_row_start(row["start"])] = value
        if result:
            self._remember(*max(result.items()))
        return result

    async def async_refresh_latest(self) -> None:
        """Refresh the last known value used by live energy estimates."""
        try:
            unit = await self.async_unit()
            rows = await self._async_executor(
                get_last_statistics, 1, self.statistic_id, False, {"mean"}
            )
        except Exception:  # keep the previous value; never fail updates
            _LOGGER.debug(
                "Power factor statistic %s is unavailable", self.statistic_id,
                exc_info=True,
            )
            return
        for row in rows.get(self.statistic_id, []):
            value = normalize_power_factor(row.get("mean"), unit)
            if value is not None:
                self._remember(_row_start(row["start"]), value)

    def _remember(self, start: datetime, value: float) -> None:
        if self.latest_start is None or start >= self.latest_start:
            self.latest_start = start
            self.latest = value
