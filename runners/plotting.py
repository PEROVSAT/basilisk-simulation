"""Experiment plots. The vehicle never imports this module.

Each function accepts its specific telemetry data container (or ``None``, which
is skipped).
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from perovsat.observations.faces import FACE_NORMALS
from perovsat.data import (
    AttitudeData,
    FacesData,
    MagData,
    PmacData,
    PowerData,
)

_FACE_ORDER = tuple(FACE_NORMALS)
_FACE_COLORS = {
    "+X": "#d62728",
    "-X": "#ff9896",
    "+Y": "#2ca02c",
    "-Y": "#98df8a",
    "+Z": "#1f77b4",
    "-Z": "#aec7e8",
}


def save_figure(fig, output_dir, filename, dpi=150, *, tight_rect=None, tight=True):
    if output_dir is None:
        raise ValueError("output_dir is required to save a figure")
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    if tight and tight_rect is None:
        fig.tight_layout()
    elif tight:
        fig.tight_layout(rect=tight_rect)
    else:
        # Importing the simulator turns on figure.autolayout, which reflows a
        # GridSpec at save time and warns when an axis has no subplot spec.
        fig.set_layout_engine("none")
    fig.savefig(path, dpi=dpi)
    plt.close(fig)
    print(f"Saved: {path}")
    return path


def _time_scale(t_s: np.ndarray) -> tuple[float, str]:
    if len(t_s) and float(t_s[-1]) > 86400.0:
        return 86400.0, "Time (days)"
    return 3600.0, "Time (hours)"


def _empty(t: np.ndarray | None) -> bool:
    return t is None or len(t) == 0


def plot_detumble_curve(attitude: AttitudeData | None, output_dir, filename="detumble_curve.png"):
    if attitude is None or _empty(attitude.t):
        return None

    t_s = np.asarray(attitude.t, dtype=np.float64)
    omega_deg = np.asarray(attitude.omega_deg, dtype=np.float64)
    omega_mag_deg = np.asarray(attitude.omega_mag_deg, dtype=np.float64)

    scale, label = _time_scale(t_s)
    t_plot = t_s / scale

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 8), sharex=True)
    ax1.plot(t_plot, omega_deg[:, 0], label=r"$\omega_x$", linewidth=0.7)
    ax1.plot(t_plot, omega_deg[:, 1], label=r"$\omega_y$", linewidth=0.7)
    ax1.plot(t_plot, omega_deg[:, 2], label=r"$\omega_z$", linewidth=0.7)
    ax1.set_ylabel("Body rate (deg/s)")
    ax1.set_title("PMAC Detumble Curve")
    ax1.grid(True, linestyle="--", alpha=0.6)
    ax1.legend()

    ax2.plot(t_plot, omega_mag_deg, color="k", linewidth=1.0)
    ax2.set_xlabel(label)
    ax2.set_ylabel(r"$|\omega|$ (deg/s)")
    ax2.grid(True, linestyle="--", alpha=0.6)

    path = save_figure(fig, output_dir, filename)
    if omega_mag_deg[0] != 0.0:
        reduction = (1.0 - omega_mag_deg[-1] / omega_mag_deg[0]) * 100.0
        change = f"({reduction:+.1f}%)"
    else:
        change = "(initial rate was 0)"
    print(
        f"\nDETUMBLE: {omega_mag_deg[0]:.3f} → {omega_mag_deg[-1]:.3f} deg/s {change}"
    )
    return path


def plot_power_history(power: PowerData | None, output_dir, filename="power_system.png"):
    if power is None or _empty(power.t):
        return None

    t_s = np.asarray(power.t, dtype=np.float64)
    generation = np.asarray(power.generation_w, dtype=np.float64)
    consumption = np.asarray(power.consumption_w, dtype=np.float64)
    net = np.asarray(power.net_w, dtype=np.float64)
    soc = np.asarray(power.soc, dtype=np.float64)

    t_hours = t_s / 3600.0
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    ax1.plot(t_hours, generation, "g-", label="Generation", linewidth=0.8)
    ax1.plot(t_hours, consumption, "r-", label="Consumption", linewidth=0.8)
    ax1.plot(t_hours, net, "b--", label="Net", linewidth=0.8)
    ax1.axhline(0, color="k", linewidth=0.5)
    ax1.set_ylabel("Power (W)")
    ax1.set_title("Power Budget")
    ax1.legend()
    ax1.grid(True, alpha=0.3)

    ax2.plot(t_hours, soc * 100.0, "b-", linewidth=0.8)
    ax2.axhline(20, color="r", linestyle="--", label="SAFE")
    ax2.axhline(40, color="orange", linestyle="--", label="LOW")
    ax2.set_xlabel("Time (hours)")
    ax2.set_ylabel("State of Charge (%)")
    ax2.set_ylim(0, 105)
    ax2.legend()
    ax2.grid(True, alpha=0.3)
    return save_figure(fig, output_dir, filename)


def plot_power_by_sink(power: PowerData | None, output_dir, filename="power_by_sink.png"):
    if power is None or _empty(power.t) or not power.sinks:
        return None

    t_hours = np.asarray(power.t, dtype=np.float64) / 3600.0
    fig, ax = plt.subplots(figsize=(12, 5))
    for name, load_w in power.sinks.items():
        load = np.asarray(load_w, dtype=np.float64)
        ax.plot(t_hours, load, label=name, linewidth=0.8)
    ax.set_xlabel("Time (hours)")
    ax.set_ylabel("Load (W)")
    ax.set_title("Power by sink")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.3)
    return save_figure(fig, output_dir, filename)


def plot_hysteresis_loops(pmac: PmacData | None, output_dir, filename="hysteresis_loop.png"):
    if pmac is None or not pmac.rods:
        return None

    rods = list(pmac.rods.values())
    n = len(rods)
    n_cols = min(4, n)
    n_rows = (n + n_cols - 1) // n_cols
    fig, axes = plt.subplots(n_rows, n_cols, figsize=(5 * n_cols, 5 * n_rows))
    axes = np.atleast_1d(axes).flatten()

    for ax, rod in zip(axes, rods):
        h_field = np.ravel(np.asarray(rod.H, dtype=np.float64))
        magnetization = np.ravel(np.asarray(rod.M, dtype=np.float64))
        mask = np.isfinite(h_field) & np.isfinite(magnetization)
        if len(h_field) == 0 or not np.any(mask):
            ax.text(0.5, 0.5, "NO DATA", transform=ax.transAxes, ha="center", va="center")
        else:
            ax.plot(h_field[mask], magnetization[mask], "b-", linewidth=0.8)
        ax.set_xlabel("H (A/m)")
        ax.set_ylabel("M (A/m)")
        ax.set_title(rod.tag)
        ax.grid(True, alpha=0.5)

    for ax in axes[n:]:
        ax.set_visible(False)

    fig.suptitle("Hysteresis Loops")
    return save_figure(fig, output_dir, filename)


def plot_rod_torques(pmac: PmacData | None, output_dir, filename="rod_torques.png"):
    if pmac is None or _empty(pmac.t) or not pmac.rods:
        return None

    t_days = np.asarray(pmac.t, dtype=np.float64) / 86400.0
    entries = [
        (rod.tag, np.asarray(rod.torque_B, dtype=np.float64))
        for rod in pmac.rods.values()
        if rod.torque_B is not None and len(rod.torque_B) > 0
    ]
    if not entries:
        return None

    n = len(entries)
    n_cols = 4
    n_rows = (n + n_cols - 1) // n_cols
    fig, axes = plt.subplots(n_rows, n_cols, figsize=(16, 4 * n_rows))
    axes = np.atleast_1d(axes).flatten()

    for idx, (tag, torque) in enumerate(entries):
        axes[idx].plot(t_days, torque[:, 0], label="x", linewidth=0.5)
        axes[idx].plot(t_days, torque[:, 1], label="y", linewidth=0.5)
        axes[idx].plot(t_days, torque[:, 2], label="z", linewidth=0.5)
        axes[idx].set_title(tag)
        axes[idx].set_xlabel("Time (days)")
        axes[idx].set_ylabel("Torque (Nm)")
        axes[idx].legend(fontsize=6)
        axes[idx].grid(True, alpha=0.3)

    for idx in range(n, len(axes)):
        axes[idx].set_visible(False)

    return save_figure(fig, output_dir, filename)


def plot_magnetic_field(mag: MagData | None, output_dir, filename="magnetic_field.png"):
    if mag is None or _empty(mag.t) or mag.B_N is None or len(mag.B_N) == 0:
        return None

    t_days = np.asarray(mag.t, dtype=np.float64) / 86400.0
    field = np.asarray(mag.B_N, dtype=np.float64)
    magnitude = np.asarray(mag.B_mag, dtype=np.float64)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 8), sharex=True)
    ax1.plot(t_days, field[:, 0], label="Bx", linewidth=0.7)
    ax1.plot(t_days, field[:, 1], label="By", linewidth=0.7)
    ax1.plot(t_days, field[:, 2], label="Bz", linewidth=0.7)
    ax1.set_ylabel("B (T)")
    ax1.legend()
    ax1.grid(True, alpha=0.3)

    ax2.plot(t_days, magnitude, "k-", linewidth=1.0)
    ax2.set_xlabel("Time (days)")
    ax2.set_ylabel("|B| (T)")
    ax2.grid(True, alpha=0.3)
    return save_figure(fig, output_dir, filename)


def _face_names(faces: FacesData) -> list[str]:
    present = set(faces.illumination) | set(faces.irradiance_w_m2)
    ordered = [name for name in _FACE_ORDER if name in present]
    ordered.extend(name for name in faces.illumination if name not in ordered)
    ordered.extend(name for name in faces.irradiance_w_m2 if name not in ordered)
    return ordered


def plot_face_irradiance(faces: FacesData | None, output_dir, filename="face_irradiance.png"):
    """Two panels: normalized illumination (%) and irradiance (W/m²) for each face."""

    if faces is None or _empty(faces.t):
        return None
    names = _face_names(faces)
    if not names:
        return None

    t_s = np.asarray(faces.t, dtype=np.float64)
    scale, label = _time_scale(t_s)
    t_plot = t_s / scale

    fig, (ax_illum, ax_irrad) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    for name in names:
        color = _FACE_COLORS.get(name)
        illumination = faces.illumination.get(name)
        irradiance = faces.irradiance_w_m2.get(name)
        if illumination is not None:
            series = np.asarray(illumination, dtype=np.float64)
            ax_illum.plot(t_plot, series * 100.0, label=name, color=color, linewidth=0.9)
        if irradiance is not None:
            series = np.asarray(irradiance, dtype=np.float64)
            ax_irrad.plot(t_plot, series, label=name, color=color, linewidth=0.9)

    ax_illum.set_ylabel("Illumination (%)")
    ax_illum.set_title("Face illumination and irradiance")
    ax_illum.set_ylim(0, 105)
    ax_illum.grid(True, alpha=0.3)
    ax_illum.legend(ncol=6, fontsize=8)

    ax_irrad.set_ylabel(r"Irradiance (W/m$^2$)")
    ax_irrad.set_xlabel(label)
    ax_irrad.set_ylim(bottom=0)
    ax_irrad.grid(True, alpha=0.3)
    ax_irrad.legend(ncol=6, fontsize=8)
    return save_figure(fig, output_dir, filename)
