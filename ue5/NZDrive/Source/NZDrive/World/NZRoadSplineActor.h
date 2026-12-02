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

	/** Register the complete map-wide road centerline & junction spatial index BEFORE building individual roads! */
	UFUNCTION(BlueprintCallable, Category="NZDrive|Road")
	static void SetGlobalRoadClearanceData(
		const TArray<FVector>& AllRoadCenterPtsCm,
		const TArray<float>& AllRoadHalfWidthsCm,
		const TArray<FVector>& AllJunctionCentersCm);

	UFUNCTION(BlueprintCallable, Category="NZDrive|Road")
	void BuildRoadFromPoints(const TArray<FVector>& WorldPointsCm);
};
