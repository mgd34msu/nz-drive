#!/usr/bin/env python3
"""RETIRED (geography agent, v55).

This script used to hand-carve an invented Kawarau outlet channel into the 2017 x 2017 heightmap. The terrain is now
built from LINZ LiDAR (scripts/real_data/build_terrain.py), which contains the real Kawarau channel, and the river bed
below the real water surface is lowered by scripts/geography/build_water.py. Running the old carve on the new terrain
would cut a fictional trench, so this file only explains that and exits. The v54 version is kept at
data/work/geography/carve_kawarau_gorge.py.v54.
"""
import sys

print(__doc__)
sys.exit(0)
