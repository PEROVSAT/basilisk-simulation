"""Hardware-in-the-loop (HITL) bridge client and Basilisk stimulus models."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from perovsat.hitl.bridge import BridgeClient, BridgeStats

if TYPE_CHECKING:
    from perovsat.hitl.imu import ImuStimulusModel


def __getattr__(name: str) -> Any:
    if name == "ImuStimulusModel":
        from perovsat.hitl.imu import ImuStimulusModel

        return ImuStimulusModel
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "BridgeClient",
    "BridgeStats",
    "ImuStimulusModel",
]
