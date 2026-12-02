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
	float TimeOfDayHours = 15.15f;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|UI")
	bool bGarageOpen = false;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|UI")
	bool bFastTravelOpen = false;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|UI")
	bool bPhotoModeActive = false;

private:
	void LoadManifestFromDisk();
	void UpdateSunForTimeOfDay();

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
};
