"""Compare the installed WMM module with the official WMM2025 geodetic vectors."""
from datetime import datetime
from pathlib import Path
import hashlib

import numpy as np


VECTORS = Path(__file__).resolve().parents[2] / 'tests/magnetic/fixtures/WMM2025_TEST_VALUES.txt'
SOURCE = 'https://www.ncei.noaa.gov/sites/default/files/2025-02/WMM2025_TEST_VALUES.txt'
# The published components have one decimal place in nT.
TOLERANCE_NT = 0.1


def geodetic_frame(height_km, latitude_deg, longitude_deg):
    """WGS84 ECEF position (metres) and rows of the local NED basis in ECEF."""
    lat, lon = np.deg2rad([latitude_deg, longitude_deg])
    slat, clat = np.sin(lat), np.cos(lat)
    slon, clon = np.sin(lon), np.cos(lon)
    flattening = 1 / 298.257223563
    e2 = flattening * (2 - flattening)
    radius = 6378137.0 / np.sqrt(1 - e2 * slat ** 2)
    height = 1000 * height_km
    pos = np.array([(radius + height) * clat * clon, (radius + height) * clat * slon,
                    (radius * (1 - e2) + height) * slat])
    basis = np.array([[-slat * clon, -slat * slon, clat], [-slon, clon, 0.0],
                      [-clat * clon, -clat * slon, -slat]])
    return pos, basis


def evaluate_epoch(rows, inertial_to_fixed, coefficient_file):
    from Basilisk.architecture import messaging
    from Basilisk.simulation import magneticFieldWMM
    from Basilisk.utilities import SimulationBaseClass, macros

    year = int(rows[0, 0])
    start = datetime(year, 1, 1)
    date = start + (datetime(year + 1, 1, 1) - start) * (rows[0, 0] - year)
    epoch = messaging.EpochMsgPayload()
    epoch.year, epoch.month, epoch.day = date.year, date.month, date.day
    epoch.hours, epoch.minutes, epoch.seconds = date.hour, date.minute, float(date.second)
    epoch_msg = messaging.EpochMsg().write(epoch)
    planet = messaging.SpicePlanetStateMsgPayload()
    planet.J20002Pfix = inertial_to_fixed.tolist()
    planet_msg = messaging.SpicePlanetStateMsg().write(planet)

    sim = SimulationBaseClass.SimBaseClass()
    sim.SetProgressBar(False)
    process = sim.CreateNewProcess('fieldProcess')
    process.addTask(sim.CreateNewTask('fieldTask', macros.sec2nano(1.0)))
    field = magneticFieldWMM.MagneticFieldWMM()
    field.configureWMMFile(str(coefficient_file))
    field.epochInMsg.subscribeTo(epoch_msg)
    field.planetPosInMsg.subscribeTo(planet_msg)
    sim.AddModelToTask('fieldTask', field)
    messages, bases = [], []
    for _, height, lat, lon, *_ in rows:
        position, basis = geodetic_frame(height, lat, lon)
        state = messaging.SCStatesMsgPayload()
        state.r_BN_N = (inertial_to_fixed.T @ position).tolist()
        messages.append(messaging.SCStatesMsg().write(state))
        field.addSpacecraftToModel(messages[-1])
        bases.append(basis)
    sim.InitializeSimulation()
    sim.ConfigureStopTime(0)
    sim.ExecuteSimulation()
    fields = [msg.read().magField_N for msg in field.envOutMsgs]
    return np.asarray([basis @ inertial_to_fixed @ value for basis, value in zip(bases, fields)]) * 1e9


def compare_wmm():
    from Basilisk.utilities.supportDataTools.dataFetcher import DataFile, get_path

    coefficients = Path(get_path(DataFile.MagneticFieldData.WMM))
    cases = np.loadtxt(VECTORS, usecols=range(7))
    errors = []
    for year in np.unique(cases[:, 0]):
        rows = cases[cases[:, 0] == year]
        for rotation in (np.eye(3), np.eye(3)[[1, 2, 0]]):
            errors.extend(evaluate_epoch(rows, rotation, coefficients) - rows[:, 4:7])
    worst = np.max(np.abs(errors), axis=0)
    return dict(source=SOURCE, vector_count=len(cases), orientations=2,
                coefficient_file=coefficients.name, coefficient_sha256=hashlib.sha256(coefficients.read_bytes()).hexdigest(),
                vectors_sha256=hashlib.sha256(VECTORS.read_bytes()).hexdigest(),
                max_absolute_NED_nT=worst.tolist(), max_absolute_nT=float(max(worst)), tolerance_nT=TOLERANCE_NT)
