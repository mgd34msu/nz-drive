#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "NZRoadSplineActor.generated.h"

class USplineComponent;
class UStaticMesh;
class UMaterialInterface;

/**
 * Procedural 1:1 Scale Waka Kotahi (NZTA) Civil-Engineered NZ Road & Bridge Spline Actor.
 * Features:
 *   - Exact arc-length Hermite tangents & adaptive curve subdivision (zero polygonal kinks!)
 *   - Seamless closed-loop circular NZ roundabouts
 *   - Real NZTA horizontal curve superelevation (progressive banking up to ±5.5 deg)
 *   - Real NZ concrete highway bridges (raised kerbs, precast concrete parapets & riverbed piers)
 *   - Global multi-road & junction spatial clearance (zero posts, guardrails, or fences EVER inside any lane!)
 */
UCLASS()
class NZDRIVE_API ANZRoadSplineActor : public AActor
{
	GENERATED_BODY()

public:
	ANZRoadSplineActor();

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="NZDrive|Road")
	TObjectPtr<USplineComponent> RoadSpline;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	FString RoadName = TEXT("State Highway 6");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	FString RoadKind = TEXT("Highway");

	/** True 1:1 NZTA road width in centimeters (760cm = 7.6m two-lane highway) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	float RoadWidthCm = 760.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	int32 SpeedLimitKph = 100;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	bool bIsClosedLoop = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	bool bIsBridge = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	bool bIsOneWay = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	int32 LaneCount = 2;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	bool bIsUrban = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> RoadSegmentMesh;

	/** Real NZ urban street deck with raised 15cm concrete kerbs & 1.8m concrete footpaths */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> UrbanRoadDeckMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> RoadMaterial;

	/** NZTA solid yellow no-overtaking centerline on blind curves, bridges & junction approaches */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> RoadNoPassMaterial;

	/** NZTA 1-way single-lane slip lane (NO centerline, NO gravel shoulder) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> RoadOneWaySingleMaterial;

	/** NZTA 1-way 2-lane carriageway (short white lane-divider dashes, NO gravel shoulder) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> RoadOneWayDualMaterial;

	/** NZTA circular roundabout circulating ring (short lane dashes, NO outer edge lines, NO gravel shoulder) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> RoadRoundaboutMaterial;

	/** Clean unmarked asphalt inside junctions, Y-splits & roundabout throats (ZERO crossing white lines!) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> RoadJunctionCleanMaterial;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> BridgeDeckMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> BridgePierMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> BridgeConcreteMaterial;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> BridgeSteelMaterial;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> GuardrailMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> MarkerPostMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> ChevronSignMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> RuralFenceMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	bool bGenerateGuardrailsOnCurves = true;

	// ------------------------------------------------------------------------------------------
	// v55 cross-section. Set from roads_engineered.json by nz_roads_v55.py. When RoadSurfaceMaterial
	// is null the actor falls back to the v54 behaviour above.
	// Left / Right are relative to the order of the road's points (spline direction).
	// ------------------------------------------------------------------------------------------

	/** Single shared road surface material (M_NZ_RoadSurface); all lane, marking and wear data goes in custom primitive data. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UMaterialInterface> RoadSurfaceMaterial;

	/** Carriageway deck meshes, one per modelled seal half-width (DeckVariantSealHalfCm, same order). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TArray<TObjectPtr<UStaticMesh>> DeckVariantMeshes;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TArray<float> DeckVariantSealHalfCm;

	/** Lateral extent of every deck variant beyond its seal edge (shoulder + buried skirt), cm. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	float DeckOuterBeyondSealCm = 260.0f;

	/** Centreline to edge of seal, cm (lanes + sealed shoulder). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	float SealHalfWidthCm = 410.0f;

	/** 0 = state highway (well maintained, heavy traffic) .. 1 = back road. Drives wear, patching, cracking, edge break. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	float MaintenanceClass = 0.5f;

	/** Edge line offset from centreline, cm; 0 = no edge lines. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	float EdgeLineOffsetCm = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	bool bGravelShoulder = true;

	/** White raised reflective pavement markers on the centreline. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	bool bCentreRRPM = false;

	/** Asphaltic concrete instead of chip seal (town centres, bridge decks). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	bool bAsphaltSurface = false;

	/** Compute yellow no-passing lines from horizontal and vertical sight distance (two-way rural roads). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	bool bNoPassingLines = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	float RoadSeed = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	bool bKerbLeft = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	bool bKerbRight = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	int32 BermLeftCm = 0;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	int32 BermRightCm = 0;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	int32 FootpathLeftCm = 0;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	int32 FootpathRightCm = 0;

	/** Kerb strip meshes keyed "B<berm>_F<path>" (each key appears twice: one mesh per side; side is taken from mesh bounds). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TArray<FString> KerbStripKeys;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TArray<TObjectPtr<UStaticMesh>> KerbStripMeshes;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UMaterialInterface> KerbMaterial;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UMaterialInterface> FootpathMaterial;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UMaterialInterface> BermMaterial;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UMaterialInterface> StructuralConcreteMaterial;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UMaterialInterface> GalvanisedMaterial;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UMaterialInterface> GirderMaterial;

	/** Bridge deck carriageway half-width the bridge mesh was modelled at (cm). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	float BridgeDeckModelHalfCm = 440.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UStaticMesh> BridgePostMesh;

	/** False = this actor builds only the bridge deck surface and markings (plain carriageway deck, no edge beams,
	 *  footpath, girders, rails, posts or piers) so the civil-structures agent can supply the real structure.
	 *  Set per bridge from roads_engineered.json "build_bridge_structure". */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	bool bBuildBridgeStructure = true;

	/** Road-network tiles (build_road_network.py) cover these areas (min X, min Y, max X, max Y in cm): carriageway
	 *  deck and kerb segments lying wholly inside one of them are not built here, so old and new roads share one surface. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TArray<FVector4> SuppressDeckBoxes;

	/** Optional seal half-width profile along the road (chainage cm -> half-width cm, ascending), e.g. a taper from
	 *  two lanes to a one-lane bridge. Empty = SealHalfWidthCm everywhere. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TArray<float> WidthStationsCm;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TArray<float> WidthHalfCm;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	float BridgePierSpacingCm = 4500.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UStaticMesh> GuardrailBeamMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UStaticMesh> GuardrailPostMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	TObjectPtr<UStaticMesh> EdgeMarkerMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road55")
	bool bEdgeMarkerPosts = false;

	/** Register the complete map-wide road centerline & junction spatial index BEFORE building individual roads! */
	UFUNCTION(BlueprintCallable, Category="NZDrive|Road")
	static void SetGlobalRoadClearanceData(
		const TArray<FVector>& AllRoadCenterPtsCm,
		const TArray<float>& AllRoadHalfWidthsCm,
		const TArray<FVector>& AllJunctionCentersCm);

	UFUNCTION(BlueprintCallable, Category="NZDrive|Road")
	void BuildRoadFromPoints(const TArray<FVector>& WorldPointsCm);

private:
	/** v55 build path (spline already populated). */
	void BuildRoad55();
};
