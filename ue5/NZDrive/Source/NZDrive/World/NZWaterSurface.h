#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "NZWaterSurface.generated.h"

/**
 * Geography (v55): real water surface query for every lake, pond, river and stream in the map extent.
 *
 * Backed by baked rasters written by scripts/geography/build_water.py (no world actors are read, so it works with
 * World Partition whatever is loaded):
 *   Content/NZData/water_surface_4m.png (+ .json)  16-bit, 0 = dry, Z_cm = 25000 + value
 *   Content/NZData/water_flow_4m.png   (+ .json)  RGBA8, RG = flow direction * speed (0.5 = 0), B = white water
 * Both are loaded lazily on first use (about 30 MB of RAM in total).
 */
UCLASS()
class NZDRIVE_API UNZWaterSurface : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** True if (XCm, YCm) is over water; OutSurfaceZCm = real water level there (world cm). */
	UFUNCTION(BlueprintPure, Category="NZDrive|Water")
	static bool GetWaterSurfaceZ(float XCm, float YCm, float& OutSurfaceZCm);

	/** Surface flow at (XCm, YCm): unit-ish direction (X east, Y south) scaled by relative speed 0..1, and white-water
	 *  amount 0..1 (rapids, falls). Zero on lakes and dry land. Multiply by ~150-300 cm/s for a river current. */
	UFUNCTION(BlueprintPure, Category="NZDrive|Water")
	static FVector2D GetWaterFlow(float XCm, float YCm, float& OutWhiteWater);

	/** Force (re)load of the rasters, e.g. after a rebuild in the editor. */
	UFUNCTION(BlueprintCallable, Category="NZDrive|Water")
	static bool ReloadWaterData();
};
