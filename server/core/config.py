import math
import os
from pathlib import Path


# Project directories
ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"

DATA_DIR.mkdir(exist_ok=True)

SAVE_FILE = DATA_DIR / "pip.json"


# Simulation settings
TIME_MULTIPLIER = float(os.environ.get("PIP_TIME_MULTIPLIER", "6.0"))
if not math.isfinite(TIME_MULTIPLIER) or TIME_MULTIPLIER <= 0:
    raise ValueError("PIP_TIME_MULTIPLIER must be a positive, finite number")

TICKS_PER_SECOND = 10
AUTOSAVE_INTERVAL = 30
MAX_SIMULATION_STEP = 60.0  # Simulated seconds

# World settings
STARTING_HOUR = 8
DAYS_PER_SEASON = 30

SEASONS = [
    "Spring",
    "Summer",
    "Autumn",
    "Winter"
]


# Creature settings
CREATURE_NAME = "Pip"
CREATURE_SPECIES = "Calico Cat"


# Biological rates per simulated hour
HUNGER_RATE = 4.0
THIRST_RATE = 5.0
ENERGY_DRAIN = 5.5
ENERGY_RECOVERY = 11.0


# Sleep thresholds
SLEEP_THRESHOLD = 15.0
WAKE_THRESHOLD = 95.0