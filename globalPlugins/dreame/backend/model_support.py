"""Model identifiers checked against the upstream Dreame Vacuum device table."""

X40_ULTRA_COMPLETE = "dreame.vacuum.r2449k"
L40_ULTRA_AE = "dreame.vacuum.r2579a"
X40_MASTER = "dreame.vacuum.r2465a"

# L40 Ultra AE r2579a has the upstream capabilities used by these controls,
# including wetness level, cleaning route, room cleansets, and sequence v2.
# Panels still validate device responses and confirm writes by reading back.
# X40 Master r2465a shares these MIoT controls and gen5 room format.
# Each control is still filtered against actual device readback.
COMMON_SETTINGS_MODELS = {X40_ULTRA_COMPLETE, L40_ULTRA_AE, X40_MASTER}

# DreameVacuumState.WAITING_FOR_TASK (29) is idle, including while an X40
# waits for its off-peak charging window. This does not by itself prove docking.
IDLE_STATES = frozenset((0, 2, 6, 8, 13, 29))
