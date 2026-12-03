#pragma once

#include "CoreMinimal.h"
#include "NZVehicleData.generated.h"

UENUM(BlueprintType)
enum class ENZDrivetrain : uint8
{
	RWD,
	AWD,
	FWD
};

USTRUCT(BlueprintType)
struct FNZPaintOption
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FString Name;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FLinearColor Color = FLinearColor::Red;

	// solid | metallic | pearl | matte
	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FString Finish = TEXT("solid");
};

/** Live instrument-cluster layout (normalised to the cluster texture: x by width, y and radii by height). */
struct FNZClusterDial
{
	FString Kind;          // rpm | speed
	FVector2D C = FVector2D(0.5, 0.5);
	float R = 0.4f, R0 = 0.0f, R1 = 0.0f, A0 = 135.f, A1 = 405.f, Max = 10000.f, Red = 0.f;
	int32 Segments = 0;    // >0: segmented arc display instead of a needle
	FLinearColor Color = FLinearColor::Red;
	FLinearColor RedColor = FLinearColor::Red;
};

/** A modelled instrument needle, rotated live about Axis through Pivot (car space). */
struct FNZNeedleSpec
{
	FString Mesh, Kind;
	FVector Pivot = FVector::ZeroVector;
	FVector Axis = FVector(-1, 0, 0);
	float MinValue = 0.f, MaxValue = 8000.f, MinAngle = 0.f, MaxAngle = 270.f;
};

/** Reflective glass driven by a rear-view scene capture. */
struct FNZMirrorSpec
{
	FString Slot, Kind;
	FVector Centre = FVector::ZeroVector;
	FVector Normal = FVector(-1, 0, 0);
	float Width = 25.f, Height = 7.f;
};

struct FNZClusterLayout
{
	bool bValid = false;
	float Aspect = 2.6667f;
	TArray<FNZClusterDial> Dials;
	FVector SpeedText = FVector(-1, -1, 0); // x, y, height
	FVector GearText = FVector(-1, -1, 0);
	FLinearColor GearColor = FLinearColor::White;
};

/**
 * One garage car. Loaded at runtime from Content/NZData/garage_cars.json, which scripts/import_vehicle.py writes
 * from the per-car JSON files (data/assets/models/cars/<id>.json, data/assets/models/porsche/<gen>/car.json).
 * Car space: +X forward, +Y right, +Z up, cm; origin midway between the axles, Z = 0 at the tyre contact patch.
 */
USTRUCT(BlueprintType)
struct FNZCarSpec
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString Id;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) int32 Year = 2024;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString Make;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString Model;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString Generation;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString Category;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) int32 PIRating = 800;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float Horsepower = 400.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float PeakTorqueNm = 480.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float MassKg = 1480.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float RedlineRPM = 8000.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float IdleRPM = 1000.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float TopSpeedKph = 290.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) ENZDrivetrain Drivetrain = ENZDrivetrain::RWD;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float FrontTorqueRatio = 0.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString EnginePosition = TEXT("front");
	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<float> GearRatios;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float FinalDrive = 3.4f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float MaxSteerDeg = 38.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float DragCoefficient = 0.33f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float TyreGrip = 1.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString EngineSound;

	// Assets
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString BodyMesh;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<FString> WheelMeshes;   // FL, FR, RL, RR
	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<FString> CaliperMeshes; // FL, FR, RL, RR ("" = none)

	// Geometry (car space)
	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<FVector> HubsCm;        // FL, FR, RL, RR
	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<float> TyreRadiusCm;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<float> TyreWidthCm;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FVector BodyMinCm = FVector(-230, -100, 0);
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FVector BodyMaxCm = FVector(230, 100, 125);
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FVector CockpitEyeCm = FVector(10, -36, 100);
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FVector DriverSeatCm = FVector(-10, -36, 35);
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString DriverMesh;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString DriverFPMesh;  // first-person body (no head) for the cockpit view
	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<FVector> HeadLampsCm;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<FVector> TailLampsCm;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) bool bOpenTop = false;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString Licence;

	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<FNZPaintOption> Paints;

	FNZClusterLayout Cluster;
	TArray<FNZNeedleSpec> Needles;
	TArray<FNZMirrorSpec> Mirrors;
	TArray<FString> Readouts; // speed | gear  (material slots readout_<kind>)

	// Compatibility with older call sites
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString MeshAssetPath;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float SuspensionMaxDropCm = 10.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) float TireFrictionScale = 3.0f;

	FString DisplayName() const
	{
		return FString::Printf(TEXT("%d %s %s"), Year, *Make, *Model);
	}

	FVector Hub(int32 i) const { return HubsCm.IsValidIndex(i) ? HubsCm[i] : FVector(i < 2 ? 132.f : -132.f, (i % 2) ? 83.f : -83.f, 35.f); }
	float Radius(int32 i) const { return TyreRadiusCm.IsValidIndex(i) ? TyreRadiusCm[i] : 35.0f; }
	bool IsPorsche() const { return Make.Equals(TEXT("Porsche"), ESearchCase::IgnoreCase); }
};

class NZDRIVE_API FNZCarCatalog
{
public:
	/** All garage cars, garage_cars.json order (458 Spider first). Never empty. */
	static const TArray<FNZCarSpec>& GetAllCars();

	/** Index of a car id, or INDEX_NONE. */
	static int32 FindIndexById(const FString& Id);

	/** Scrolling window for a garage list that shows VisibleRows rows with the selection kept in view. */
	static void GetGarageWindow(int32 SelectedIndex, int32 VisibleRows, int32& OutFirst, int32& OutLast);

	/** Re-read garage_cars.json (e.g. after a car was imported while the editor was open). */
	static void Reload();
};
