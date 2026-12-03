#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "NZCivilLibrary.generated.h"

class UStaticMesh;
class UMaterialInterface;

/**
 * Civil-structures helpers for the Python world assembly (nz_civil.py):
 *  - batch ground probing against the landscape only (signs, posts, fences, piers sit on whatever terrain is loaded);
 *  - one instanced host actor per streaming cell and mesh, with optional per-instance custom data
 *    (sign faces read their atlas rectangle from it).
 */
UCLASS()
class NZDRIVE_API UNZCivilLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** Landscape surface Z (cm) under each XY; Fallback where no landscape was hit. */
	UFUNCTION(BlueprintCallable, Category = "NZDrive|Civil")
	static TArray<float> ProbeGroundHeights(UObject* WorldContextObject, const TArray<FVector2D>& PointsXY, float Fallback = -1000000000.0f);

	/** Spawn one actor holding one HISM with the given world-space transforms. CustomData is flattened
	 *  (NumCustomFloats per instance, may be empty). Returns the actor. */
	UFUNCTION(BlueprintCallable, Category = "NZDrive|Civil")
	static AActor* SpawnCivilInstances(UObject* WorldContextObject, UStaticMesh* Mesh, UMaterialInterface* OverrideMaterial,
		const FString& Label, const FString& FolderPath, const TArray<FTransform>& Transforms, const TArray<float>& CustomData,
		int32 NumCustomFloats, float CullDistanceCm, bool bCastShadow, bool bCollision);
};
