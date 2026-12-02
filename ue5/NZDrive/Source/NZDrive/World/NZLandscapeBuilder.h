#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "NZLandscapeBuilder.generated.h"

class ALandscape;
class ULandscapeGrassType;
class UMaterialExpression;
class UMaterialExpressionLandscapeGrassOutput;
class UMaterialInterface;
class USkeletalMesh;
class UStaticMesh;

/**
 * Automated 1:1 Real-World Southern New Zealand UE5 World Builder:
 *  - Imports 16-bit PNG heightmaps at exact centimeter 1:1 metric scale
 *  - Configures GPU LandscapeGrassType procedural alpine meadow carpets across all 231 km²
 *  - Scatters organic alpine forest groves, silver ferns, shrubs & Otago schist boulders via HISM
 */
UCLASS()
class NZDRIVE_API UNZLandscapeBuilder : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	UFUNCTION(BlueprintCallable, Category="NZDrive|WorldBuilder")
	static ALandscape* ImportHeightmap16Bit(
		UObject* WorldContextObject,
		const FString& HeightmapPngPath,
		FVector LocationCm,
		FVector Scale,
		UMaterialInterface* LandscapeMaterial
	);

	UFUNCTION(BlueprintCallable, Category="NZDrive|WorldBuilder")
	static void ConfigureAlpineGrassType(
		ULandscapeGrassType* GrassType,
		const TArray<UStaticMesh*>& GrassMeshes,
		const TArray<UStaticMesh*>& WildflowerMeshes,
		const TArray<UStaticMesh*>& FernMeshes
	);

	UFUNCTION(BlueprintCallable, Category="NZDrive|WorldBuilder")
	static void WireGrassOutput(
		UMaterialExpressionLandscapeGrassOutput* GrassOutput,
		ULandscapeGrassType* GrassType,
		UMaterialExpression* DensityExpr
	);

	UFUNCTION(BlueprintCallable, Category="NZDrive|WorldBuilder")
	static int32 PopulateAlpineBiome(
		UObject* WorldContextObject,
		const TArray<FVector>& FocusCentersCm,
		const TArray<FVector>& RoadExclusionPointsCm,
		float LakeElevCm,
		const TArray<UStaticMesh*>& GrassMeshes,
		const TArray<UStaticMesh*>& ShrubMeshes,
		const TArray<UStaticMesh*>& TreeMeshes,
		const TArray<UStaticMesh*>& BoulderMeshes
	);

	/** Spawn a GPU-instanced HISM actor for true 3D Southern NZ architectural prefabs in populated urban zones! */
	UFUNCTION(BlueprintCallable, Category="NZDrive|WorldBuilder")
	static int32 SpawnUrbanBuildingsHISM(
		UObject* WorldContextObject,
		UStaticMesh* PrefabMesh,
		const FString& GroupLabel,
		const TArray<FTransform>& Transforms,
		float MaxDrawDistanceCm = 220000.0f
	);

	/** Spawn a lightweight GPU-instanced HISM actor for road signs, pavement markings, aprons, driveways & parked vehicles! */
	UFUNCTION(BlueprintCallable, Category="NZDrive|WorldBuilder")
	static int32 SpawnPropsHISM(
		UObject* WorldContextObject,
		UStaticMesh* Mesh,
		int32 OverrideMatSlot,
		UMaterialInterface* OverrideMat,
		const FString& GroupLabel,
		const TArray<FTransform>& Transforms,
		float MaxDrawDistanceCm = 65000.0f,
		bool bCastShadow = false,
		bool bEnableCollision = false
	);

	/** Scatter GPU-instanced UE5.9 Quixel Megaplants (Nanite Skinned Foliage) across Southern New Zealand! */
	UFUNCTION(BlueprintCallable, Category="NZDrive|WorldBuilder")
	static int32 PopulateMegaplantsBiome(
		UObject* WorldContextObject,
		const TArray<FVector>& FocusCentersCm,
		const TArray<FVector>& RoadExclusionPointsCm,
		float LakeElevCm,
		const TArray<USkeletalMesh*>& ConiferMeshes,
		const TArray<USkeletalMesh*>& PoplarMeshes,
		const TArray<USkeletalMesh*>& DeciduousMeshes,
		const TArray<USkeletalMesh*>& UnderstoryMeshes
	);
	/** Scatter terrain-snapped town driveways, property fences, garden hedges, hillside foundation plinths, utility poles & 4-wheeled parked cars! */
	UFUNCTION(BlueprintCallable, Category="NZDrive|WorldBuilder")
	static int32 SpawnTownLotDressing(
		UObject* WorldContextObject,
		const TArray<FVector>& BuildingLocationsCm,
		const TArray<float>& BuildingYawsDeg,
		const TArray<FVector>& RoadCenterPointsCm,
		UStaticMesh* DrivewayMesh,
		UMaterialInterface* DrivewayMat,
		UStaticMesh* FenceMesh,
		const TArray<UStaticMesh*>& HedgeMeshes,
		const TArray<UStaticMesh*>& UrbanPropMeshes,
		UStaticMesh* PlinthMesh = nullptr,
		UStaticMesh* ParkedBodyMesh = nullptr,
		UStaticMesh* ParkedWheelMesh = nullptr
	);

	/** Bake all SphereReflectionCaptures & SkyLight cubemap right before saving the level! */
	UFUNCTION(BlueprintCallable, Category="NZDrive|WorldBuilder")
	static void BakeReflectionCaptures(UObject* WorldContextObject);
};
