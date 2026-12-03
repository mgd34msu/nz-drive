// NZ-Drive runtime streaming guard, prestreaming and profiler. Owner: world-streaming agent.
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "WorldPartition/WorldPartitionStreamingSource.h"
#include "NZStreamingSubsystem.generated.h"

/**
 * - Prestream points: extra World Partition streaming sources (teleport / fast travel / capture targets).
 * - Fall guard: while the cells under the player pawn are not loaded, the pawn is held (gravity off,
 *   velocity zero) and IsWaitingForStreaming() is true, so the HUD can show a loading state.
 * - Profiler: -NZStreamProfile=<json> parks, then moves the player pawn along a route at a set speed and
 *   writes per-frame timings, loaded level counts and process memory to CSV (see data/work/streaming/).
 */
UCLASS()
class NZDRIVE_API UNZStreamingSubsystem : public UTickableWorldSubsystem, public IWorldPartitionStreamingSourceProvider
{
	GENERATED_BODY()

public:
	virtual bool ShouldCreateSubsystem(UObject* Outer) const override;
	virtual void OnWorldBeginPlay(UWorld& InWorld) override;
	virtual void Deinitialize() override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	// IWorldPartitionStreamingSourceProvider
	virtual bool GetStreamingSources(TArray<FWorldPartitionStreamingSource>& OutSources) const override;
	virtual const UObject* GetStreamingSourceOwner() const override { return this; }

	/** Stream around LocationCm for LifetimeSeconds (as if a player stood there). */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming")
	void AddPrestreamPoint(FVector LocationCm, float LifetimeSeconds = 15.f);

	/** True while the fall guard holds the player pawn because cells under it are not loaded yet. */
	UFUNCTION(BlueprintPure, Category = "NZStreaming")
	bool IsWaitingForStreaming() const { return bHoldingPawn; }

	/** Disable the fall guard (e.g. while a cutscene moves the pawn deliberately). */
	UFUNCTION(BlueprintCallable, Category = "NZStreaming")
	void SetFallGuardEnabled(bool bEnabled) { bFallGuard = bEnabled; }

private:
	struct FPrestream { FVector Location; double Expire; };
	TArray<FPrestream> Prestream;
	bool bStarted = false;
	bool bPartitioned = false;
	bool bFallGuard = true;
	bool bHoldingPawn = false;
	double HoldStart = 0.0;
	double BeginPlayTime = 0.0;
	bool bFirstFrameLogged = false;
	bool bFirstStreamedLogged = false;

	void UpdateFallGuard();

	// ---- profiler ----
	struct FProfile
	{
		bool bActive = false;
		FString Name;
		TArray<FVector> Route;
		TArray<double> RouteDist;
		double SpeedCmS = 0.0;
		double ParkSeconds = 20.0;
		double SettleTimeout = 120.0;
		bool bExit = true;
		bool bMemReport = true;
		FString OutCsv;
		int32 Phase = 0;  // 0 wait streamed, 1 parked, 2 driving, 3 done
		double PhaseStart = 0.0;
		double Travelled = 0.0;
		TArray<FString> Rows;
		int32 Hitches50 = 0, Hitches100 = 0;
		double MaxDtMs = 0.0, SumDt = 0.0;
		int64 Frames = 0;
		double PeakRssMb = 0.0;
		bool bPhysicsWasOn = false;
		int64 UnstreamedFrames = 0;
		struct FShot { FString Name; FVector Loc; double Yaw = 0.0; };
		TArray<FShot> Shots;
		TArray<double> DriveShotsCm;
		int32 NextDriveShot = 0;
		FString ShotDir, ShotPrefix;
		int32 ShotIndex = -1;
		int32 ShotFrames = 0;
		bool bShotSent = false;
	} Prof;

	void StartProfileIfRequested();
	void TickProfile(float DeltaTime);
	void FinishProfile();
	void TickShots();
	void Screenshot(const FString& Name);
};
