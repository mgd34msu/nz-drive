// NZ-Drive world streaming (World Partition) helpers. Owner: world-streaming agent.
// Contract: Content/Python/NZ_STREAMING.md. Python front end: Content/Python/nz_streaming.py.
#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "NZStreamingLibrary.generated.h"

class UStaticMesh;
class UMaterialInterface;
class UHLODLayer;
class ALandscape;

USTRUCT(BlueprintType)
struct FNZStreamingGridSpec
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZStreaming")
	FName Name = TEXT("Main");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZStreaming")
	int32 CellSizeCm = 20000;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZStreaming")
	float LoadingRangeCm = 60000.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZStreaming")
	FVector2D OriginCm = FVector2D::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZStreaming")
	bool bBlockOnSlowStreaming = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZStreaming")
	int32 Priority = 0;
};

UCLASS()
class NZDRIVE_API UNZStreamingLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	// ---------------- editor (level build) ----------------

	/** Make the world partitioned (if it is not), use the RuntimeSpatialHash with aligned grid levels and
	 *  location placement of small actors, and replace its runtime grids with Grids. Editor only. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming", meta = (WorldContext = "WorldContextObject"))
	static bool ConfigureWorldPartition(UObject* WorldContextObject, const TArray<FNZStreamingGridSpec>& Grids);

	/** Set runtime grid, spatial loading, HLOD layer and outliner folder of an actor. Editor only. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming")
	static bool SetActorStreaming(AActor* Actor, FName RuntimeGrid, bool bSpatiallyLoaded, UHLODLayer* HLODLayer, FName FolderPath);

	/** Spawn one host actor with one (H)ISM component holding Transforms (world space). The actor is placed at
	 *  the centre of the instances so its bounds centre decides its cell. Editor only. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming", meta = (WorldContext = "WorldContextObject"))
	static AActor* SpawnInstancedActor(UObject* WorldContextObject, UStaticMesh* Mesh, const TArray<UMaterialInterface*>& Materials,
		const TArray<FTransform>& Transforms, const FString& Label, float CullDistanceCm, bool bCollision, bool bCastShadow, bool bHierarchical);

	/** Split an actor that spans several cells into one actor per cell. Instanced static and instanced skinned
	 *  components are split by instance location; other primitive components (static mesh, spline mesh) move
	 *  whole to the cell of their bounds centre. Non-primitive components (splines, scene roots, gameplay data)
	 *  stay on the original actor, which is made always loaded only if it still has non-trivial content.
	 *  Returns the new per-cell actors. Editor only. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming")
	static TArray<AActor*> SplitActorForStreaming(AActor* Actor, float CellSizeCm, FVector2D OriginCm, UHLODLayer* HLODLayer, FName RuntimeGrid, FName FolderPrefix);

	/** Split a landscape into ALandscapeStreamingProxy actors of GridSizeInComponents^2 components and put them
	 *  on RuntimeGrid with HLODLayer. Returns the number of streaming proxies. Editor only. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming")
	static int32 PartitionLandscape(ALandscape* Landscape, int32 GridSizeInComponents, FName RuntimeGrid, UHLODLayer* HLODLayer);

	/** Create or update an HLOD layer asset (not saved; save with EditorAssetLibrary). LayerType: Instancing,
	 *  MeshMerge, MeshSimplify, MeshApproximate. Editor only. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming")
	static UHLODLayer* EnsureHLODLayer(const FString& AssetPath, const FString& LayerType, int32 CellSizeCm, float LoadingRangeCm, bool bSpatiallyLoaded, UHLODLayer* ParentLayer);

	/** Contract check. Returns one line per problem. GridNames/MaxExtentCm give the allowed 2D extent per grid. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming", meta = (WorldContext = "WorldContextObject"))
	static TArray<FString> ValidateStreaming(UObject* WorldContextObject, const TArray<FName>& GridNames, const TArray<float>& MaxExtentCm);

	/** Counts of actors, components, instances, landscape components etc. in the loaded world (for profiling). */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming", meta = (WorldContext = "WorldContextObject"))
	static FString DescribeLoadedWorld(UObject* WorldContextObject);

	/** Scratch levels: import only the part of a 16-bit PNG heightmap that covers [MinCm, MaxCm] (snapped out to
	 *  whole components), keeping the full map's landscape coordinates (so landscape-UV materials map exactly as
	 *  in the full level) and world position. LocationCm/Scale as for UNZLandscapeBuilder::ImportHeightmap16Bit(Ex)
	 *  (LocationCm = centre of the full map). Editor only. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming", meta = (WorldContext = "WorldContextObject"))
	static ALandscape* ImportLandscapeRegion(UObject* WorldContextObject, const FString& HeightmapPngPath, FVector LocationCm, FVector Scale,
		UMaterialInterface* LandscapeMaterial, int32 SectionQuads, int32 NumSubsections, FVector2D MinCm, FVector2D MaxCm,
		int32 CollisionMipLevel = 0, float LOD0ScreenSize = 0.5f, float LODDistributionSetting = 1.25f);

	/** Scratch levels: remove everything of Actor outside the 2D box (instances, components); destroys the actor if
	 *  nothing is left inside. Landscapes are left alone. Returns true if the actor survives. Editor only. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming")
	static bool CropActorToBounds(AActor* Actor, FVector2D MinCm, FVector2D MaxCm);

	// ---------------- runtime (game) ----------------

	/** True if every spatially loaded cell intersecting a circle of RadiusCm around LocationCm is loaded and
	 *  visible (true at once for a non-partitioned world). */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming", meta = (WorldContext = "WorldContextObject"))
	static bool IsStreamingCompleteAt(UObject* WorldContextObject, FVector LocationCm, float RadiusCm = 30000.f);

	/** Blocking: add a streaming source at LocationCm, load until the area within RadiusCm is streamed (or
	 *  TimeoutSeconds), then flush texture/Nanite streaming requests. For capture, teleport and loading screens. */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming", meta = (WorldContext = "WorldContextObject"))
	static bool FlushStreamingAt(UObject* WorldContextObject, FVector LocationCm, float RadiusCm = 30000.f, float TimeoutSeconds = 30.f);
};
