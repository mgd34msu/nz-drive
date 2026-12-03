#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "NZHorizonGameMode.generated.h"

USTRUCT(BlueprintType)
struct FNZSpawnSpot
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly)
	FString Name;

	UPROPERTY(BlueprintReadOnly)
	FString Description;

	UPROPERTY(BlueprintReadOnly)
	FVector LocationCm = FVector::ZeroVector;

	UPROPERTY(BlueprintReadOnly)
	float YawDeg = 0.0f;
};

USTRUCT(BlueprintType)
struct FNZFestivalZone
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly)
	FString Name;

	UPROPERTY(BlueprintReadOnly)
	FString Kind; // SpeedTrap, DriftZone, TimeTrial

	UPROPERTY(BlueprintReadOnly)
	FVector StartCm = FVector::ZeroVector;

	UPROPERTY(BlueprintReadOnly)
	TArray<FVector> CheckpointsCm;

	UPROPERTY(BlueprintReadOnly)
	TArray<float> StarTargets = { 160.f, 225.f, 290.f };
};

UCLASS()
class NZDRIVE_API ANZHorizonGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	ANZHorizonGameMode();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	UFUNCTION(BlueprintCallable, Category="NZDrive|Horizon")
	void PushBanner(const FString& Title, const FString& Subtitle);

	UFUNCTION(BlueprintCallable, Category="NZDrive|Horizon")
	void ToggleGarageUI();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Horizon")
	void ToggleFastTravelUI();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Horizon")
	void TogglePhotoMode();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Graphics")
	void ApplyQualityPreset(bool bShowcase);

	UFUNCTION(BlueprintCallable, Category="NZDrive|Graphics")
	void ToggleQualityPreset();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Horizon")
	void CycleTimeOfDayPreset();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Horizon")
	void FastTravelToSpot(int32 SpotIndex);

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	TArray<FNZSpawnSpot> SpawnSpots;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	TArray<FNZFestivalZone> FestivalZones;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	int64 TotalSkillScore = 0;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	float ChainPoints = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	float ChainMultiplier = 1.0f;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	FString ChainLabel;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	FString BannerTitle;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	FString BannerSubtitle;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	float BannerTimer = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Horizon")
	float TimeOfDayHours = 16.55f;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Graphics")
	bool bShowcaseQualityActive = false;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|UI")
	bool bGarageOpen = false;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|UI")
	bool bFastTravelOpen = false;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|UI")
	bool bPhotoModeActive = false;

private:
	struct FNZBatchShot
	{
		FString OutputPath;
		int32 SpawnIdx = -1;
		bool bHasTeleport = false;
		FVector TeleportLoc = FVector::ZeroVector;
		float TeleportYaw = 0.0f;
		float LaneOffsetCm = 110.0f;
		int32 CamMode = 0;
		int32 CarIdx = 0;
		float TimeHours = 16.55f;
		float CruiseKph = 0.0f;
		bool bHasFreeCam = false;
		FVector FreeCamLoc = FVector::ZeroVector;
		FRotator FreeCamRot = FRotator::ZeroRotator;
		float FreeCamFov = 58.0f;
		bool bHideHud = false;
		bool bMirrors = true;
		bool bUseShowcase = true;
		FString CarId;
		float LeadM = 160.0f;
		FVector2D BeamFlip = FVector2D(-1.0f, -1.0f);
	};

	/** Any OSM road polyline (all kinds), for the capture autopilot and road-name logging. */
	struct FNZRoadPoly
	{
		FString Name;
		TArray<FVector> Pts;
		float WidthCm = 700.0f;
		bool bOneway = false;
	};

	struct FNZTrafficRoad
	{
		TArray<FVector> Points;
		TArray<float> CumDist;
		float TotalLen = 0.0f;
	};

	struct FNZTrafficCar
	{
		TWeakObjectPtr<AActor> Actor;
		int32 RoadIdx = 0;
		float DistCm = 0.0f;
		float DirSign = 1.0f;
		float SpeedCms = 1600.0f;
	};

	void LoadManifestFromDisk();
	void UpdateSunForTimeOfDay();
	void RefreshDuskStreetlights(const FVector& FocusLoc);
	void LoadTrafficRoads();
	void RepopulateAITrafficAround(const FVector& FocusLoc);
	void TickAITraffic(float DeltaSeconds);
	void LoadBatchShots(const FString& JsonPath);
	void BeginNextBatchShot();

	// Capture autopilot: builds a connected path along the real road network and drives the car along it with
	// pure-pursuit steering and speed control (real Chaos physics, left lane, NZ left-hand traffic).
	void LoadAllRoads();
	bool BuildDrivePath(const FVector& Loc, float YawDeg, float BackCm, float AheadCm, float& OutS0);
	FVector DrivePathAt(float S, FVector* OutDir) const;
	float DrivePathProject(const FVector& Loc, float& OutLateralCm);
	float DrivePathMaxCurvature(float S0, float S1) const;
	void TickAutopilot(class ANZChaosVehiclePawn* Car, float DeltaSeconds, float CruiseKph);
	FString NearestRoadName(const FVector& Loc, float* OutDistCm = nullptr) const;

	float ChainBankTimer = 0.0f;
	float ZoneCooldown = 0.0f;
	FString AutoCapturePath;
	FString WaterShotPath;
	float AutoCaptureTimer = 0.0f;
	bool bCaptureRequested = false;
	bool bPhysicsTestActive = false;
	bool bWaterShotTaken = false;
	bool bMovedToLakeStage = false;
	float PhysicsTestTime = 0.0f;
	float TestPeakSpeedKph = 0.0f;
	float TestMaxSlipDeg = 0.0f;
	float TestMaxRollDeg = 0.0f;
	float TestMaxWaterDepthCm = 0.0f;
	float TestLaunchYawDeg = 0.0f;
	float TestMaxStraightDriftDeg = 0.0f;
	int32 TestMaxGear = 1;
	bool bTestWaterRecovered = false;
	bool bPrePhotoShowcaseState = false;

	// Multi-shot batch runner state (-NZBatchShots=...)
	TArray<FNZBatchShot> BatchShots;
	int32 BatchIndex = -1;
	int32 BatchFrames = 0;
	int32 BatchSampleFrames = 0;
	double BatchSampleSec = 0.0;
	float BatchShotTimer = 0.0f;
	bool bBatchCaptureSent = false;
	int32 BatchPostCaptureFrames = 0;

	TArray<FNZRoadPoly> AllRoads;
	bool bAllRoadsLoaded = false;
	TArray<FVector> DrivePath;
	TArray<float> DriveCum;
	float DriveLaneOffCm = 180.0f;
	int32 DriveNearIdx = 0;
	float DrivePrevYaw = 0.0f;
	float SteerGainDegPerInput = 22.0f;
	float AutopilotLatErrCm = 0.0f;
	bool bAutopilotActive = false;

	// Live left-hand NZ AI traffic & dusk streetlamp lights
	TArray<FNZTrafficRoad> TrafficRoads;
	TArray<FNZTrafficCar> TrafficCars;
	TArray<FVector> QldcLampPositions;
	TArray<TWeakObjectPtr<AActor>> ActiveDuskLights;
	bool bTrafficLoaded = false;
};
