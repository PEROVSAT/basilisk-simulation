# Native validation on this Windows host

The repository's `.venv` and `.build/merge-venv` were created in a Linux
container (`/usr/local/bin/python3.13`). They cannot serve as Windows Python
environments. At the start of the November 16, 2026 validation run, Docker was
absent, WSL had no installed distribution, and the available Windows Python had
no Basilisk package. Consequently the native tests were skipped.

A separate `.build/bsk-windows` environment now contains `bsk==2.10.2` and
`bsk-sdk==2.10.2`, matching the repository pins. Microsoft Visual Studio 2022
C++ Build Tools were installed under `.build/vs-buildtools`, with the Windows
SDK and installer components in their standard system locations. The signed
Microsoft installer returned exit code 0. The existing Linux environments were
preserved.

## Build the plugins

Run from `G:\basilisk-simulation` in PowerShell:

```powershell
& .build/vs-buildtools/Common7/Tools/Launch-VsDevShell.ps1 -Arch amd64 -HostArch amd64 -SkipAutomaticLocation
$env:PATH = 'G:/basilisk-simulation/.build/bsk-windows/Scripts;' + $env:PATH
$env:CMAKE_ARGS = '-DPEROVSAT_PROTOCOL_ROOT=G:/basilisk-simulation/.build/perovsat-protocol'
& .build/bsk-windows/Scripts/python.exe -m pip install --no-build-isolation -e .
```

The local protocol checkout is pinned to
`4afb3c143f1aab69f2dac92f98ca8f71be7d0a96`, exactly as in `CMakeLists.txt`.
Windows Git's Schannel backend failed with `SEC_E_NO_CREDENTIALS`; the pinned
dependency was fetched using `git -c http.sslBackend=openssl clone`, without
changing global Git settings or disabling certificate verification.

## Run verification

```powershell
$env:BSK_SUPPORT_DATA_CACHE = 'G:/basilisk-simulation/.build/bsk-support-data'
& .build/bsk-windows/Scripts/python.exe -m unittest discover -s tests -v
& .build/bsk-windows/Scripts/python.exe -m experiments.magnetic_validation.run_validation --native --orbital --output experiments/magnetic_validation/output_windows_native
```

The cache override avoids an inaccessible default cache outside the workspace.
WMM2025 and the SPICE files have been fetched through Basilisk's support-data
loader. `pytest` is installed because Basilisk's utility modules import it even
when the caller uses `unittest`.

Installation, build and test logs are stored under `.build/bsk-windows-*.log`.
The experiment produces its own `results.json` and `report.md`; those record
individual outcomes and limitations. Installing the runtime alone establishes
neither numerical correctness nor agreement with flight measurements.
