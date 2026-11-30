# Quetzal-1 flight benchmark

This milestone qualifies real 1U flight telemetry for a future PEROVSAT magnetic-model validation. It does not run a simulation, fit hysteresis parameters, or establish predictive agreement.

Read [the findings and plots](output/report.md) and [the sourced parameter inventory](PARAMETERS.md). The immutable source revision, download URLs, SHA256 hashes and attribution are in [sources.json](sources.json). Downloaded workbooks stay unchanged and are excluded from Git; derived CSV files are also excluded because the commands below reproduce them.

## Run

From the repository root, in a Python environment with NumPy, pandas, openpyxl and matplotlib:

```powershell
python -m experiments.flight_validation.quetzal1.run
```

The first run downloads about 48 MB of published source files, verifies hashes, extracts the workbook, then writes the reports and plots. Extraction may take several minutes. No Basilisk installation is needed for this data-only stage. To reuse an extraction whose checksum matches the preceding completed run:

```powershell
python -m experiments.flight_validation.quetzal1.run --cached
python -m unittest discover -s tests/flight_validation -v
```

For this Windows workspace, Python was not on PATH. The verified invocation is:

```powershell
$env:PYTHONPATH = 'G:/basilisk-simulation/.build/magnetic-deps;G:/basilisk-simulation'
& 'C:/Users/abdul/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' -m experiments.flight_validation.quetzal1.run --cached
```

The task-local `.build/magnetic-deps` supplies matplotlib. On another machine, install the four analysis dependencies into your chosen virtual environment. Version and script hashes for the completed run are recorded in [provenance.json](output/provenance.json).

## Outputs and interpretation

- `telemetry_extracted.csv`: all source columns, plus the original Excel row number.
- `first14days_flagged.csv`: all early records and independent gyro/magnetometer quality flags.
- `first14days_gyro.csv`: usable early gyro records; near-zero magnetometer values do not disqualify the gyro.
- `daily_summary.csv`: statistics within deployment-relative days; these are received-sample statistics, not time averages.
- `event_intervals.csv`: intervals containing reset/configuration changes, not exact disturbance times.
- `summary.json`, three PNG plots and `report.md`: coverage, quantization, rates and limitations.

The energy trace is only a proxy using the reported diagonal inertia and assumed matching gyro/body axes. `mag_candidate` screens finite communicated measurements above 1 microtesla; it does not certify calibration or represent an Earth-field truth vector. No gaps are interpolated. The paper's late Y-axis range differs from the supplied archive, so axis signs are retained pending independent verification.

## Next validation experiment

1. Resolve frame mapping, acquisition time versus reception time, historical orbit provenance, installed rod properties and magnetic geometry. Record measured, inferred and assumed inputs separately.
2. Reproduce Quetzal-1 hardware in a separate configuration: its rods are 1 mm diameter, and its permanent moment points along body -Z. Do not overwrite PEROVSAT's spacecraft configuration.
3. Verify the native magnetic modules and integration convergence before interpreting flight agreement. This host currently lacks a usable Basilisk runtime.
4. Freeze input uncertainty ranges before comparison. Use days 0–7 for diagnosis; reserve days 7–14 as a held-out interval. If fitting is necessary, label fitted inputs and evaluate only untouched data as validation evidence.
5. Evaluate simulations at actual observation times. Compare axis-rate distributions, angular-speed envelopes, residual spin and interval-bounded settling time. Match quantization and sampling in the observation model. Do not use interpolated telemetry or proxy energy as independent ground truth.
6. Report ensemble coverage and sensitivity alongside errors. Define a settling threshold and observation policy before computing a settling metric; a 24.69-hour gap cannot yield a precise crossing time. Claim only the components and operating regime supported by the experiment.

## Attribution

Source telemetry: Quetzal-1 CubeSat Team (2022), Universidad del Valle de Guatemala, [published repository](https://github.com/Quetzal-1-CubeSat-Team/quetzal1-telemetry/tree/86b512f52cad6cba850f63cd46f4dbb03ded93c3), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Derived telemetry tables and plots retain that license and attribution. Changes comprise parsing, quality flags, statistics and plots; original measurements are preserved. The source license is downloaded alongside the workbooks.
