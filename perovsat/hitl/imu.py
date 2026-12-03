"""Basilisk SysModel publishing IMU stimulus frames to a ``BridgeClient``."""

from __future__ import annotations

import time
from typing import Any

from Basilisk.architecture import sysModel
from perovsat_protocol import Frame, ImuStimulus

from perovsat.config import ConfigError
from perovsat.hitl.bridge import BridgeClient
from perovsat.observations.imu import extract_imu_sample

# Reserved by perovsat-protocol. A producer never emits this sequence.
SEQUENCE_INVALID = 0xFFFFFFFF


def next_sequence(seq: int) -> int:
    """Return the next sequence number, skipping ``0xFFFFFFFF``.

    ``0xFFFFFFFE`` wraps to ``0``. The reserved value is never issued.
    """
    seq = int(seq)
    if seq == SEQUENCE_INVALID - 1:
        return 0
    return seq + 1


class ImuStimulusModel(sysModel.SysModel):
    """Read ``sc_state``, guard tick-0 NaNs, and send ``ImuStimulus`` frames."""

    def __init__(
        self,
        sc_state_msg: Any,
        bridge: BridgeClient,
        *,
        source_address: int = 252,
        destination_address: int = 1,
        scenario_epoch_utc_ns: int | None = None,
    ) -> None:
        super().__init__()
        if sc_state_msg is None:
            raise ValueError("ImuStimulusModel requires sc_state_msg")
        source = int(source_address)
        destination = int(destination_address)
        if source == destination:
            raise ConfigError(
                "bridge.source_address and bridge.destination_address must differ, "
                f"got {source}"
            )
        self.ModelTag = "imuStimulus"
        self._sc_state = sc_state_msg
        self._bridge = bridge
        self.source_address = source
        self.destination_address = destination
        self._epoch_ns = (
            None if scenario_epoch_utc_ns is None else int(scenario_epoch_utc_ns)
        )
        self._sequence = 0
        self._stepped = False

    def Reset(self, current_time: int) -> None:
        del current_time
        self._sequence = 0
        self._stepped = False

    def UpdateState(self, current_time: int) -> None:
        sample = extract_imu_sample(
            self._sc_state.read(),
            sim_time_ns=int(current_time),
            stepped=self._stepped,
        )
        time_sent = (
            time.time_ns()
            if self._epoch_ns is None
            else self._epoch_ns + sample.sim_time_ns
        )
        frame = Frame(
            destination=self.destination_address,
            source=self.source_address,
            time_sent=time_sent,
            body=ImuStimulus(
                sequence=self._sequence,
                accel_m_s2=sample.accel_m_s2,
                gyro_rad_s=sample.gyro_rad_s,
                temperature_c=sample.temperature_c,
            ),
        )
        self._bridge.send(frame)
        self._sequence = next_sequence(self._sequence)
        self._stepped = True


__all__ = [
    "SEQUENCE_INVALID",
    "ImuStimulusModel",
    "next_sequence",
]
