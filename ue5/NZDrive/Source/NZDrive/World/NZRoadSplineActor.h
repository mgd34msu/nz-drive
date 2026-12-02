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
	TObjectPtr<UStaticMesh> RoadSegmentMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> RoadMaterial;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> BridgeDeckMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UStaticMesh> BridgePierMesh;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="NZDrive|Road")
	TObjectPtr<UMaterialInterface> BridgeConcreteMaterial;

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
