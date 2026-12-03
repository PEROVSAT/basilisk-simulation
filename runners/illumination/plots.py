"""Figures for the payload illumination survey.

The math lives in ``perovsat.observations.sun_angles``. These functions only draw.
"""

from __future__ import annotations

from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np

from perovsat.observations.sun_angles import (
    PAYLOAD_FACES,
    DetumbleStages,
    PayloadOrbit,
    percentile_band,
)
from runners.plotting import save_figure

_FACE_COLORS = {"+Z": "#1f77b4", "-X": "#d62728"}
_ROLE_COLORS = {"minimum": "#d62728", "nominal": "#222222", "maximum": "#1f77b4"}
_STAGE_COLORS = {"tumble": "#f6d0cb", "capture": "#f8e7b0", "locked": "#d7ead3"}
_TUMBLE_COLORS = ("#444444", "#2ca02c", "#9467bd")


@dataclass(frozen=True)
class RegimeView:
    """One orbit of recorded incidence inside a detumble regime."""

    name: str
    beta_deg: float
    latitude_deg: np.ndarray
    shadow: np.ndarray
    incidence: dict[str, np.ndarray]
    roll_best_deg: np.ndarray | None = None
    roll_worst_deg: np.ndarray | None = None


@dataclass(frozen=True)
class TumbleView:
    """Sunlit incidence samples from one tumbling orbit."""

    label: str
    incidence: dict[str, np.ndarray]


def plot_payload_stages(
    t_s: np.ndarray,
    omega_mag_deg_s: np.ndarray,
    alignment_deg: np.ndarray,
    roll_deg_s: np.ndarray,
    stages: DetumbleStages,
    regimes: list[RegimeView],
    tumble_cdfs: list[TumbleView],
    output_dir,
    filename: str = "payload_stages.png",
    *,
    spans_orbit: bool = False,
):
    """Body rate, field alignment, and one orbit of sun angle from each regime."""

    t = np.asarray(t_s, dtype=np.float64)
    scale, unit = (86400.0, "Time (days)") if t[-1] > 2.0 * 86400.0 else (3600.0, "Time (hours)")
    clock = t / scale

    fig = plt.figure(figsize=(12, 12))
    grid = fig.add_gridspec(5, 3, height_ratios=[1.0, 1.0, 1.0, 1.15, 1.2], hspace=0.45, wspace=0.28)
    ax_rate = fig.add_subplot(grid[0, :])
    ax_align = fig.add_subplot(grid[1, :], sharex=ax_rate)
    ax_roll = fig.add_subplot(grid[2, :], sharex=ax_rate)
    regime_axes = [fig.add_subplot(grid[3, index]) for index in range(3)]
    ax_cdf = fig.add_subplot(grid[4, :])

    _shade_stages(ax_rate, stages, scale, legend=True)
    _shade_stages(ax_align, stages, scale, legend=False)
    _shade_stages(ax_roll, stages, scale, legend=False)
    ax_rate.plot(clock, omega_mag_deg_s, color="black", lw=0.7)
    ax_rate.set_ylabel("|ω| (deg/s)")
    ax_rate.set_ylim(bottom=0.0)
    ax_rate.set_title("Detumble of the payload faces")
    ax_align.plot(clock, alignment_deg, color="#1f77b4", lw=0.7)
    ax_align.axhline(45, color="0.4", lw=0.6, ls="--")
    ax_align.axhline(15, color="0.4", lw=0.6, ls=":")
    ax_align.set_ylabel("+Z to B (deg)")
    ax_align.set_ylim(0, 180)
    ax_roll.plot(clock, roll_deg_s, color="#d62728", lw=0.7)
    ax_roll.axhline(0, color="0.5", lw=0.5)
    ax_roll.set_ylabel("roll rate (deg/s)")
    ax_roll.set_xlabel(unit)
    plt.setp(ax_rate.get_xticklabels(), visible=False)
    plt.setp(ax_align.get_xticklabels(), visible=False)
    for axis in (ax_rate, ax_align, ax_roll):
        axis.grid(True, alpha=0.3)

    by_name = {view.name: view for view in regimes}
    for axis, name in zip(regime_axes, ("tumble", "capture", "locked")):
        view = by_name.get(name)
        _plot_regime(axis, view, name, spinning=spans_orbit and name == "locked")
    regime_axes[0].set_ylabel("Incidence (deg)")

    for index, view in enumerate(tumble_cdfs):
        color = _TUMBLE_COLORS[index % len(_TUMBLE_COLORS)]
        for face, style in (("+Z", "-"), ("-X", "--")):
            samples = view.incidence.get(face)
            if samples is None or len(samples) == 0:
                continue
            xs, ys = _cdf(samples)
            ax_cdf.plot(xs, ys, color=color, ls=style, lw=1.2, label=f"{view.label} {face}")
    ax_cdf.set_xlim(0, 180)
    ax_cdf.set_ylim(0, 1)
    ax_cdf.set_xlabel("Sunlit incidence (deg)")
    ax_cdf.set_ylabel("Cumulative fraction")
    ax_cdf.set_title("Tumble sun-angle distribution")
    ax_cdf.grid(True, alpha=0.3)
    if tumble_cdfs:
        ax_cdf.legend(fontsize=7, ncol=3, loc="lower right")

    fig.suptitle(
        "Tumble until the one-orbit median +Z/B angle stays below 45°. "
        "Locked once that median stays below 15° and the 90th percentile below 25°.",
        fontsize=9,
        y=0.995,
    )
    fig.subplots_adjust(top=0.93, hspace=0.55, wspace=0.28)
    return save_figure(fig, output_dir, filename, tight=False)


def plot_locked_ensemble(
    orbits: list[PayloadOrbit],
    spans_orbit: bool,
    output_dir,
    filename: str = "payload_orbits.png",
):
    """Beta ensemble of locked sun angle versus argument of latitude."""

    from perovsat.observations.sun_angles import extreme_orbit, nominal_orbit

    nominal = nominal_orbit(orbits)
    fig, axes = plt.subplots(2, 1, figsize=(12, 9.0), sharex=True)
    for axis, face in zip(axes, PAYLOAD_FACES):
        minimum = extreme_orbit(orbits, face, lowest=True)
        maximum = extreme_orbit(orbits, face, lowest=False)
        _draw_face_ensemble(axis, orbits, face, minimum, nominal, maximum, spans_orbit)
        axis.set_ylabel("Incidence (deg)")
    axes[-1].set_xlabel("Argument of latitude (deg)")
    axes[-1].set_xlim(0, 360)
    if spans_orbit:
        caption = (
            "Locked orbits over the beta cycle. +Z is the sun angle on the magnet axis.\n"
            "Spinning -X: solid lines are the best roll, dash-dot is the average over a turn. Eclipse is shaded. 0° is face-on."
        )
    else:
        caption = (
            "Locked orbits over the beta cycle. Curves are the geometric sun angle.\n"
            "Shading is eclipse on the highlighted orbits. 0° is face-on."
        )
    fig.suptitle(caption, fontsize=9)
    return save_figure(fig, output_dir, filename, tight_rect=(0, 0, 1, 0.92))


def plot_clustering(
    orbits: list[PayloadOrbit],
    output_dir,
    filename: str = "payload_clustering.png",
):
    """Median incidence against beta, and the incidence distribution of each orbit."""

    from perovsat.observations.sun_angles import (
        extreme_orbit,
        near_nominal_fraction,
        nominal_orbit,
    )

    nominal = nominal_orbit(orbits)
    fig = plt.figure(figsize=(12, 6.2))
    grid = fig.add_gridspec(2, 2, width_ratios=[1.15, 1.0], hspace=0.38, wspace=0.28)
    ax_scatter = fig.add_subplot(grid[:, 0])
    cdf_axes = [fig.add_subplot(grid[0, 1]), fig.add_subplot(grid[1, 1])]

    notes = []
    for face, color in _FACE_COLORS.items():
        betas = np.array([orbit.beta_deg for orbit in orbits], dtype=np.float64)
        medians = np.array([orbit.median_facing_deg[face] for orbit in orbits], dtype=np.float64)
        finite = np.isfinite(medians)
        order = np.argsort(betas[finite])
        ax_scatter.plot(
            betas[finite][order],
            medians[finite][order],
            color=color,
            lw=0.9,
            alpha=0.85,
            label=face,
            zorder=2,
        )
        minimum = extreme_orbit(orbits, face, lowest=True)
        maximum = extreme_orbit(orbits, face, lowest=False)
        _scatter_orbits(ax_scatter, orbits, face, color, nominal)
        _annotate_extreme(ax_scatter, minimum, face, "min", 8 if face == "+Z" else -16)
        _annotate_extreme(ax_scatter, maximum, face, "max", 8 if face == "+Z" else -16)
        share = near_nominal_fraction(orbits, face, nominal)
        notes.append(f"{face}: {share * 100:.0f}% of orbits within 10° of nominal")

    ax_scatter.axvline(nominal.beta_deg, color="black", lw=0.8, ls="--", label="nominal β", zorder=1)
    ax_scatter.scatter([], [], marker="*", c="black", s=70, label="insertion")
    ax_scatter.set_ylim(0, 180)
    pad = 5.0
    betas = [orbit.beta_deg for orbit in orbits]
    ax_scatter.set_xlim(min(betas) - pad, max(betas) + pad)
    ax_scatter.set_xlabel("Beta (deg)")
    ax_scatter.set_ylabel("Median sunlit incidence while facing (deg)")
    ax_scatter.set_title("How close the year sits to nominal")
    ax_scatter.grid(True, alpha=0.3)
    ax_scatter.legend(fontsize=7, loc="upper right")
    ax_scatter.text(
        0.02,
        0.02,
        "\n".join(notes),
        transform=ax_scatter.transAxes,
        va="bottom",
        fontsize=8,
        bbox={"boxstyle": "round", "facecolor": "white", "alpha": 0.9, "edgecolor": "0.8"},
    )

    for axis, face in zip(cdf_axes, PAYLOAD_FACES):
        _plot_cdfs(axis, orbits, face, nominal)
        axis.set_ylabel("Cumulative fraction")
        axis.set_title(f"{face} sunlit incidence")
    cdf_axes[-1].set_xlabel("Incidence (deg)")
    fig.subplots_adjust(left=0.08, right=0.98, bottom=0.09, top=0.94, hspace=0.42, wspace=0.28)
    return save_figure(fig, output_dir, filename, tight=False)


def _shade_stages(axis, stages: DetumbleStages, scale: float, *, legend: bool) -> None:
    spans = [stages.tumble]
    if stages.capture is not None:
        spans.append(stages.capture)
    if stages.locked is not None:
        spans.append(stages.locked)
    labeled = set()
    for span in spans:
        if span.end_s <= span.start_s:
            continue
        label = span.name if span.name not in labeled else None
        labeled.add(span.name)
        axis.axvspan(
            span.start_s / scale,
            span.end_s / scale,
            color=_STAGE_COLORS[span.name],
            alpha=0.85,
            lw=0,
            label=label,
            zorder=0,
        )
    if legend and labeled:
        axis.legend(fontsize=7, loc="upper right")


def _plot_regime(axis, view: RegimeView | None, name: str, *, spinning: bool = False) -> None:
    axis.set_xlim(0, 360)
    axis.set_ylim(0, 180)
    axis.set_xlabel("Argument of latitude (deg)")
    axis.grid(True, alpha=0.3)
    axis.axhline(90, color="0.5", lw=0.5, ls=":")
    if view is None or view.latitude_deg.size == 0:
        axis.set_title(name)
        axis.text(0.5, 0.5, "not reached", transform=axis.transAxes, ha="center", va="center")
        return
    _shade_sample_eclipse(axis, view.latitude_deg, view.shadow)
    title = f"{name}, β = {view.beta_deg:+.0f}°"
    if spinning and view.roll_best_deg is not None and view.roll_worst_deg is not None:
        latitude, (plus_z, best, worst) = _break_wrap(
            view.latitude_deg,
            view.incidence["+Z"],
            view.roll_best_deg,
            view.roll_worst_deg,
        )
        axis.fill_between(latitude, best, worst, color="#f4c7c3", alpha=0.9, zorder=1, label="-X roll envelope")
        axis.plot(latitude, plus_z, color=_FACE_COLORS["+Z"], lw=1.1, zorder=3, label="+Z")
        axis.plot(latitude, best, color=_FACE_COLORS["-X"], lw=1.1, zorder=3, label="-X best roll")
        axis.plot(latitude, worst, color=_FACE_COLORS["-X"], lw=0.9, ls=":", zorder=3, label="-X worst roll")
        title = f"locked at end of run, β = {view.beta_deg:+.0f}°"
    else:
        latitude, broken = _break_wrap(view.latitude_deg, *(view.incidence[face] for face in PAYLOAD_FACES))
        for face, series in zip(PAYLOAD_FACES, broken):
            axis.plot(latitude, series, color=_FACE_COLORS[face], lw=1.0, label=face)
        if name == "locked":
            title = f"locked at end of run, β = {view.beta_deg:+.0f}°"
    axis.set_title(title)
    axis.legend(fontsize=7, loc="upper right")


def _draw_face_ensemble(axis, orbits, face, minimum, nominal, maximum, spans_orbit: bool) -> None:
    latitude = orbits[0].latitude_deg
    roles = (("minimum", minimum), ("nominal", nominal), ("maximum", maximum))
    for role, orbit in roles:
        _shade_binned_eclipse(axis, latitude, orbit.eclipse, _ROLE_COLORS[role])
    if face == "-X" and spans_orbit:
        _draw_spinning_face(axis, orbits, latitude, roles)
        return
    low, mid, high = percentile_band([orbit.curves[face] for orbit in orbits])
    if face == "-X":
        best_low, _, _ = percentile_band([orbit.best_deg for orbit in orbits])
        _, _, worst_high = percentile_band([orbit.worst_deg for orbit in orbits])
        axis.fill_between(
            latitude, best_low, worst_high, color="#f4c7c3", alpha=0.9, zorder=1, label="other clock angles"
        )
        if nominal.best_deg is not None and nominal.worst_deg is not None:
            axis.plot(latitude, nominal.best_deg, color="0.2", lw=0.9, ls="--", zorder=5, label="nominal best roll")
            axis.plot(latitude, nominal.worst_deg, color="0.2", lw=0.9, ls=":", zorder=5, label="nominal worst roll")
    axis.fill_between(latitude, low, high, color="#b0b6bc", alpha=0.55, zorder=2, label="10–90% of orbits")
    for orbit in orbits:
        axis.plot(latitude, orbit.curves[face], color="0.45", lw=0.6, alpha=0.4, zorder=3)
    axis.plot(latitude, mid, color="0.15", lw=1.0, ls="-.", zorder=4, label="ensemble median")
    for role, orbit in roles:
        axis.plot(
            latitude,
            orbit.curves[face],
            color=_ROLE_COLORS[role],
            lw=1.8,
            zorder=5,
            label=f"{role}  β = {orbit.beta_deg:+.0f}°",
        )
    axis.axhline(90, color="0.45", lw=0.6, ls=":", zorder=3)
    axis.set_ylim(0, 180)
    axis.set_title("+Z, the magnet axis" if face == "+Z" else _minus_x_title(False))
    axis.grid(True, alpha=0.3)
    axis.legend(fontsize=7, ncol=2, loc="upper right")


def _draw_spinning_face(axis, orbits, latitude, roles) -> None:
    """-X while it spins about the magnet.

    The average of the incidence angle over a full turn sits near 90° even
    when the face regularly passes through much smaller angles. The solid
    lines are the best roll at each latitude, which is where the difference
    between betas shows up. The pink band is every other clock angle.
    """

    best_low, _, best_high = percentile_band([orbit.best_deg for orbit in orbits])
    _, _, worst_high = percentile_band([orbit.worst_deg for orbit in orbits])
    _, spin_mid, _ = percentile_band([orbit.curves["-X"] for orbit in orbits])
    axis.fill_between(
        latitude, best_low, worst_high, color="#f4c7c3", alpha=0.9, zorder=1, label="roll envelope"
    )
    axis.fill_between(
        latitude, best_low, best_high, color="#b0b6bc", alpha=0.55, zorder=2, label="10–90% of best roll"
    )
    for orbit in orbits:
        axis.plot(latitude, orbit.best_deg, color="0.45", lw=0.6, alpha=0.35, zorder=3)
    axis.plot(latitude, spin_mid, color="0.15", lw=1.1, ls="-.", zorder=4, label="spin-average angle")
    for role, orbit in roles:
        axis.plot(
            latitude,
            orbit.best_deg,
            color=_ROLE_COLORS[role],
            lw=1.8,
            zorder=5,
            label=f"{role} best roll  β = {orbit.beta_deg:+.0f}°",
        )
    nominal = next(orbit for role, orbit in roles if role == "nominal")
    if nominal.worst_deg is not None:
        axis.plot(latitude, nominal.worst_deg, color="0.2", lw=0.9, ls=":", zorder=5, label="nominal worst roll")
    axis.axhline(90, color="0.45", lw=0.6, ls=":", zorder=3)
    axis.set_ylim(0, 180)
    axis.set_title("-X spinning about +Z: solid lines are the best roll, dash-dot is the average angle")
    axis.grid(True, alpha=0.3)
    axis.legend(fontsize=7, ncol=2, loc="upper right")


def _minus_x_title(spans_orbit: bool) -> str:
    if spans_orbit:
        return "-X, spinning about the magnet (line is the spin average)"
    return "-X, settled roll (dashed lines are the other clock angles)"


def _scatter_orbits(axis, orbits, face, color, nominal) -> None:
    for orbit in orbits:
        value = orbit.median_facing_deg[face]
        if not np.isfinite(value):
            continue
        axis.scatter(
            [orbit.beta_deg],
            [value],
            s=120 if orbit.insertion else 28,
            marker="*" if orbit.insertion else "o",
            color=color,
            edgecolors="black" if orbit is nominal else color,
            linewidths=1.1 if orbit is nominal else 0.0,
            zorder=4 if orbit.insertion or orbit is nominal else 3,
        )


def _annotate_extreme(axis, orbit: PayloadOrbit, face: str, role: str, dy: float) -> None:
    value = orbit.median_facing_deg[face]
    if not np.isfinite(value):
        axis.annotate(
            f"{face} {role}: no sun",
            (orbit.beta_deg, 170),
            textcoords="offset points",
            xytext=(4, dy),
            fontsize=7,
            color=_ROLE_COLORS["minimum" if role == "min" else "maximum"],
        )
        return
    axis.annotate(
        f"{face} {role} {value:.0f}°",
        (orbit.beta_deg, value),
        textcoords="offset points",
        xytext=(4, dy),
        fontsize=7,
        color=_ROLE_COLORS["minimum" if role == "min" else "maximum"],
    )


def _plot_cdfs(axis, orbits: list[PayloadOrbit], face: str, nominal: PayloadOrbit) -> None:
    from perovsat.observations.sun_angles import extreme_orbit

    minimum = extreme_orbit(orbits, face, lowest=True)
    maximum = extreme_orbit(orbits, face, lowest=False)
    special = {id(minimum), id(nominal), id(maximum)}
    insertion = next((orbit for orbit in orbits if orbit.insertion), None)
    if insertion is not None:
        special.add(id(insertion))
    for orbit in orbits:
        if id(orbit) in special:
            continue
        xs, ys = _cdf(orbit.sunlit_incidence_deg[face])
        if xs.size:
            axis.plot(xs, ys, color="0.78", lw=0.6, zorder=1)
    drawn = []
    if insertion is not None and insertion is not minimum and insertion is not nominal and insertion is not maximum:
        drawn.append(("insertion", insertion, "#7a7a7a", "--"))
    drawn.extend(
        (
            ("minimum", minimum, _ROLE_COLORS["minimum"], "-"),
            ("nominal", nominal, _ROLE_COLORS["nominal"], "-"),
            ("maximum", maximum, _ROLE_COLORS["maximum"], "-"),
        )
    )
    for label, orbit, color, style in drawn:
        xs, ys = _cdf(orbit.sunlit_incidence_deg[face])
        if xs.size == 0:
            continue
        axis.plot(xs, ys, color=color, lw=1.6, ls=style, label=f"{label} β={orbit.beta_deg:+.0f}°", zorder=3)
    axis.set_xlim(0, 180)
    axis.set_ylim(0, 1)
    axis.grid(True, alpha=0.3)
    axis.legend(fontsize=7, loc="lower right")


def _shade_binned_eclipse(axis, latitude: np.ndarray, eclipse: np.ndarray, color: str) -> None:
    if latitude.size < 2:
        return
    width = float(latitude[1] - latitude[0])
    start = None
    stop = None
    for center, flag in zip(latitude, eclipse):
        left = float(center) - width / 2.0
        right = float(center) + width / 2.0
        if flag and start is None:
            start = left
            stop = right
        elif flag:
            stop = right
        elif start is not None:
            axis.axvspan(start, stop, color=color, alpha=0.10, lw=0, zorder=0)
            start = None
    if start is not None:
        axis.axvspan(start, stop, color=color, alpha=0.10, lw=0, zorder=0)


def _shade_sample_eclipse(axis, latitude: np.ndarray, shadow: np.ndarray) -> None:
    eclipsed = np.asarray(shadow) < 0.5
    index = 0
    count = latitude.size
    while index < count:
        if not eclipsed[index]:
            index += 1
            continue
        end = index
        while end + 1 < count and eclipsed[end + 1] and 0.0 <= latitude[end + 1] - latitude[end] < 30.0:
            end += 1
        left = float(min(latitude[index], latitude[end]))
        right = float(max(latitude[index], latitude[end]))
        axis.axvspan(left - 0.4, right + 0.4, color="0.45", alpha=0.18, lw=0, zorder=0)
        index = end + 1


def _break_wrap(latitude: np.ndarray, *rows: np.ndarray):
    breaks = list(np.where(np.diff(latitude) < -90.0)[0] + 1)
    breaks.append(latitude.size)
    lat_parts = []
    row_parts = [[] for _ in rows]
    start = 0
    for end in breaks:
        lat_parts.append(latitude[start:end])
        lat_parts.append(np.array([np.nan]))
        for index, row in enumerate(rows):
            row_parts[index].append(row[start:end])
            row_parts[index].append(np.array([np.nan]))
        start = end
    return np.concatenate(lat_parts), [np.concatenate(parts) for parts in row_parts]


def _cdf(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    values = np.sort(np.asarray(samples, dtype=np.float64))
    values = values[np.isfinite(values)]
    if values.size == 0:
        return values, values
    return values, np.arange(1, values.size + 1, dtype=np.float64) / values.size
