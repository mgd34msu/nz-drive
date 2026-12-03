#!/usr/bin/env python3
"""
Export high-detail 2012 Lamborghini Aventador LP700-4 GLB -> clean UE5-scale StaticMeshes:
  - SM_Aventador_Body.obj  (exterior + full interior + digital gauges + carbon rear wing/diffuser, +X forward, +Y right, +Z up, ground Z=0)
  - SM_Aventador_Wheel.obj (single right-side wheel+tire+caliper centered at origin, outer rim face = +Y, radius ~36cm)
  - Extracts embedded Aventador atlas & detail textures to data/assets/aaa_generated/vehicles/aventador/
"""
import json
import math
import os
import struct
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    """Aventador now goes through the generic importer (scripts/import_vehicle.py + data/assets/models/cars/lamborghini_aventador.json)."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import import_vehicle
    e = import_vehicle.build_car(os.path.join(ROOT, "data/assets/models/cars/lamborghini_aventador.json"))
    import_vehicle.write_garage({e["id"]: e})


if __name__ == "__main__":
    main()
