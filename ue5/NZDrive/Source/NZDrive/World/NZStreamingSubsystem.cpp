// NZ-Drive runtime streaming guard, prestreaming and profiler. Owner: world-streaming agent.
#include "World/NZStreamingSubsystem.h"
#include "World/NZStreamingLibrary.h"

#include "Engine/World.h"
#include "Engine/Engine.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "Kismet/GameplayStatics.h"
#include "Components/PrimitiveComponent.h"
#include "WorldPartition/WorldPartition.h"
#include "WorldPartition/WorldPartitionSubsystem.h"
#include "HAL/PlatformMemory.h"
#include "HAL/PlatformTime.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Dom/JsonObject.h"
#include "HAL/IConsoleManager.h"
#include "CoreGlobals.h"
#include "UnrealClient.h"
#include "CollisionQueryParams.h"

DEFINE_LOG_CATEGORY_STATIC(LogNZStreamGuard, Log, All);

static TAutoConsoleVariable<int32> CVarNZFallGuard(TEXT("nz.Stream.FallGuard"), 1, TEXT("Hold the player pawn while cells under it are not loaded (World Partition)."));

static FAutoConsoleCommandWithWorldAndArgs GNZStreamDescribe(
	TEXT("nz.Stream.Describe"),
	TEXT("Log counts of loaded actors, components, instances, meshes and textures."),
	FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>&, UWorld* World)
	{
		UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] DESCRIBE %s"), *UNZStreamingLibrary::DescribeLoadedWorld(World));
	}));

bool UNZStreamingSubsystem::ShouldCreateSubsystem(UObject* Outer) const
{
	UWorld* W = Cast<UWorld>(Outer);
	return W && (W->WorldType == EWorldType::Game || W->WorldType == EWorldType::PIE);
}

void UNZStreamingSubsystem::OnWorldBeginPlay(UWorld& InWorld)
{
	Super::OnWorldBeginPlay(InWorld);
	bStarted = true;
	BeginPlayTime = FPlatformTime::Seconds();
	bPartitioned = InWorld.GetWorldPartition() != nullptr;
	if (bPartitioned)
	{
		if (UWorldPartitionSubsystem* WPS = InWorld.GetSubsystem<UWorldPartitionSubsystem>())
		{
			WPS->RegisterStreamingSourceProvider(this);
		}
	}
	UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] BeginPlay %s partitioned=%d (%.2f s after process start)"), *InWorld.GetName(), bPartitioned ? 1 : 0, FPlatformTime::Seconds() - GStartTime);
	StartProfileIfRequested();
}

void UNZStreamingSubsystem::Deinitialize()
{
	if (UWorld* W = GetWorld())
	{
		if (UWorldPartitionSubsystem* WPS = W->GetSubsystem<UWorldPartitionSubsystem>())
		{
			WPS->UnregisterStreamingSourceProvider(this);
		}
	}
	Super::Deinitialize();
}

TStatId UNZStreamingSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UNZStreamingSubsystem, STATGROUP_Tickables);
}

void UNZStreamingSubsystem::AddPrestreamPoint(FVector LocationCm, float LifetimeSeconds)
{
	Prestream.Add({ LocationCm, FPlatformTime::Seconds() + LifetimeSeconds });
}

bool UNZStreamingSubsystem::GetStreamingSources(TArray<FWorldPartitionStreamingSource>& OutSources) const
{
	const double Now = FPlatformTime::Seconds();
	int32 i = 0;
	for (const FPrestream& P : Prestream)
	{
		if (P.Expire < Now) continue;
		FWorldPartitionStreamingSource S(FName(*FString::Printf(TEXT("NZPrestream_%d"), i++)), P.Location, FRotator::ZeroRotator,
			EStreamingSourceTargetState::Activated, /*bBlockOnSlowLoading*/ false, EStreamingSourcePriority::Highest, /*bRemote*/ false);
		OutSources.Add(S);
	}
	return i > 0;
}

void UNZStreamingSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	if (!bStarted) return;
	const double Now = FPlatformTime::Seconds();
	Prestream.RemoveAll([Now](const FPrestream& P) { return P.Expire < Now; });

	if (!bFirstFrameLogged)
	{
		bFirstFrameLogged = true;
		UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] FIRST FRAME %.2f s after process start"), Now - GStartTime);
	}
	if (!bFirstStreamedLogged)
	{
		APawn* P = UGameplayStatics::GetPlayerPawn(GetWorld(), 0);
		if (P && UNZStreamingLibrary::IsStreamingCompleteAt(GetWorld(), P->GetActorLocation(), 30000.f))
		{
			bFirstStreamedLogged = true;
			UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] STREAMED AROUND PLAYER %.2f s after process start (%.2f s after BeginPlay)"), Now - GStartTime, Now - BeginPlayTime);
		}
	}

	if (Prof.bActive)
	{
		TickProfile(DeltaTime);
	}
	else
	{
		UpdateFallGuard();
	}
}

void UNZStreamingSubsystem::UpdateFallGuard()
{
	if (!bPartitioned || !bFallGuard || CVarNZFallGuard.GetValueOnGameThread() == 0) return;
	APawn* Pawn = UGameplayStatics::GetPlayerPawn(GetWorld(), 0);
	if (!Pawn) return;
	UPrimitiveComponent* Root = Cast<UPrimitiveComponent>(Pawn->GetRootComponent());
	const bool bReady = UNZStreamingLibrary::IsStreamingCompleteAt(GetWorld(), Pawn->GetActorLocation(), 5000.f);
	if (!bReady && !bHoldingPawn)
	{
		bHoldingPawn = true;
		HoldStart = FPlatformTime::Seconds();
		if (Root && Root->IsSimulatingPhysics())
		{
			Root->SetEnableGravity(false);
			Root->SetPhysicsLinearVelocity(FVector::ZeroVector);
			Root->SetPhysicsAngularVelocityInDegrees(FVector::ZeroVector);
		}
		UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] HOLD pawn at (%.0f, %.0f, %.0f): cells not loaded"), Pawn->GetActorLocation().X, Pawn->GetActorLocation().Y, Pawn->GetActorLocation().Z);
	}
	else if (bHoldingPawn)
	{
		if (Root && Root->IsSimulatingPhysics())
		{
			Root->SetPhysicsLinearVelocity(FVector::ZeroVector);
		}
		if (bReady)
		{
			bHoldingPawn = false;
			if (Root) Root->SetEnableGravity(true);
			UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] RELEASE pawn after %.2f s"), FPlatformTime::Seconds() - HoldStart);
		}
	}
}

// ------------------------------------------------------------------------------------------------- profiler
void UNZStreamingSubsystem::StartProfileIfRequested()
{
	FString Path;
	if (!FParse::Value(FCommandLine::Get(), TEXT("NZStreamProfile="), Path) || Path.IsEmpty()) return;
	FString Text;
	if (!FFileHelper::LoadFileToString(Text, *Path))
	{
		UE_LOG(LogNZStreamGuard, Error, TEXT("[NZStreaming] PROFILE: cannot read %s"), *Path);
		return;
	}
	TSharedPtr<FJsonObject> J;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), J) || !J.IsValid()) return;
	Prof = FProfile();
	Prof.Name = J->GetStringField(TEXT("name"));
	Prof.OutCsv = J->GetStringField(TEXT("out_csv"));
	Prof.SpeedCmS = J->GetNumberField(TEXT("speed_kph")) / 0.036;
	J->TryGetNumberField(TEXT("park_s"), Prof.ParkSeconds);
	J->TryGetNumberField(TEXT("settle_timeout_s"), Prof.SettleTimeout);
	J->TryGetBoolField(TEXT("exit"), Prof.bExit);
	J->TryGetBoolField(TEXT("memreport"), Prof.bMemReport);
	const TArray<TSharedPtr<FJsonValue>>* Pts = nullptr;
	if (J->TryGetArrayField(TEXT("route_cm"), Pts))
	{
		double D = 0.0;
		for (const TSharedPtr<FJsonValue>& V : *Pts)
		{
			const TArray<TSharedPtr<FJsonValue>>& A = V->AsArray();
			const FVector P(A[0]->AsNumber(), A[1]->AsNumber(), A[2]->AsNumber());
			if (Prof.Route.Num() > 0) D += FVector::Dist2D(Prof.Route.Last(), P);
			Prof.Route.Add(P);
			Prof.RouteDist.Add(D);
		}
	}
	const TArray<TSharedPtr<FJsonValue>>* ShotArr = nullptr;
	if (J->TryGetArrayField(TEXT("shots"), ShotArr))
	{
		for (const TSharedPtr<FJsonValue>& V : *ShotArr)
		{
			const TSharedPtr<FJsonObject>& O = V->AsObject();
			FProfile::FShot Sh;
			Sh.Name = O->GetStringField(TEXT("name"));
			const TArray<TSharedPtr<FJsonValue>>& L = O->GetArrayField(TEXT("loc_cm"));
			Sh.Loc = FVector(L[0]->AsNumber(), L[1]->AsNumber(), L[2]->AsNumber());
			Sh.Yaw = O->GetNumberField(TEXT("yaw"));
			Prof.Shots.Add(Sh);
		}
	}
	const TArray<TSharedPtr<FJsonValue>>* DShots = nullptr;
	if (J->TryGetArrayField(TEXT("drive_shots_m"), DShots))
	{
		for (const TSharedPtr<FJsonValue>& V : *DShots) Prof.DriveShotsCm.Add(V->AsNumber() * 100.0);
	}
	J->TryGetStringField(TEXT("shot_dir"), Prof.ShotDir);
	J->TryGetStringField(TEXT("shot_prefix"), Prof.ShotPrefix);
	FParse::Value(FCommandLine::Get(), TEXT("NZStreamShotPrefix="), Prof.ShotPrefix);
	if (Prof.Route.Num() < 2) { UE_LOG(LogNZStreamGuard, Error, TEXT("[NZStreaming] PROFILE: route needs 2+ points")); return; }
	Prof.bActive = true;
	Prof.Phase = 0;
	Prof.PhaseStart = FPlatformTime::Seconds();
	Prof.Rows.Add(TEXT("t_s,phase,dt_ms,x_cm,y_cm,levels,rss_mb,area_streamed"));
	AddPrestreamPoint(Prof.Route[0], 600.f);
	UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] PROFILE %s: %d route points, %.1f km at %.0f km/h"), *Prof.Name, Prof.Route.Num(), Prof.RouteDist.Last() / 100000.0, Prof.SpeedCmS * 0.036);
}

void UNZStreamingSubsystem::TickProfile(float DeltaTime)
{
	UWorld* W = GetWorld();
	APawn* Pawn = UGameplayStatics::GetPlayerPawn(W, 0);
	if (!Pawn) return;
	const double Now = FPlatformTime::Seconds();
	const double InPhase = Now - Prof.PhaseStart;
	UPrimitiveComponent* Root = Cast<UPrimitiveComponent>(Pawn->GetRootComponent());

	auto PlaceAt = [&](double Dist)
	{
		int32 i = 1;
		while (i < Prof.RouteDist.Num() - 1 && Prof.RouteDist[i] < Dist) ++i;
		const double D0 = Prof.RouteDist[i - 1], D1 = Prof.RouteDist[i];
		const double T = D1 > D0 ? FMath::Clamp((Dist - D0) / (D1 - D0), 0.0, 1.0) : 0.0;
		const FVector P = FMath::Lerp(Prof.Route[i - 1], Prof.Route[i], T);
		const FVector Dir = (Prof.Route[i] - Prof.Route[i - 1]).GetSafeNormal2D();
		const FRotator Rot(0.0, Dir.Rotation().Yaw, 0.0);
		Pawn->SetActorLocationAndRotation(P + FVector(0, 0, 12.0), Rot, false, nullptr, ETeleportType::TeleportPhysics);
		if (APlayerController* PC = UGameplayStatics::GetPlayerController(W, 0))
		{
			PC->SetControlRotation(FRotator(-6.0, Rot.Yaw, 0.0));
		}
	};

	if (Root && Root->IsSimulatingPhysics())
	{
		Prof.bPhysicsWasOn = true;
		Root->SetSimulatePhysics(false);
	}

	if (Prof.Phase == 4)
	{
		TickShots();
		return;
	}

	if (Prof.Phase == 0)
	{
		PlaceAt(0.0);
		if (UNZStreamingLibrary::IsStreamingCompleteAt(W, Pawn->GetActorLocation(), 30000.f) || InPhase > Prof.SettleTimeout)
		{
			UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] PROFILE initial streaming settled in %.2f s (%.2f s after process start)"), InPhase, Now - GStartTime);
			Prof.Phase = 1;
			Prof.PhaseStart = Now;
		}
		return;
	}

	FPlatformMemoryStats Mem = FPlatformMemory::GetStats();
	const double RssMb = Mem.UsedPhysical / 1048576.0;
	int32 Levels = 0;
	for (ULevel* L : W->GetLevels()) if (L) ++Levels;
	const bool bStreamed = UNZStreamingLibrary::IsStreamingCompleteAt(W, Pawn->GetActorLocation(), 30000.f);

	if (Prof.Phase == 1)
	{
		PlaceAt(0.0);
		if (InPhase > Prof.ParkSeconds)
		{
			UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] PROFILE parked: rss=%.0f MB %s"), RssMb, *UNZStreamingLibrary::DescribeLoadedWorld(W));
			if (Prof.bMemReport && GEngine) GEngine->Exec(W, TEXT("memreport -full"));
			Prof.Phase = 2;
			Prof.PhaseStart = FPlatformTime::Seconds();
			Prof.Travelled = 0.0;
			return;
		}
	}
	else if (Prof.Phase == 2)
	{
		Prof.Travelled += Prof.SpeedCmS * DeltaTime;
		PlaceAt(Prof.Travelled);
		const double DtMs = DeltaTime * 1000.0;
		Prof.Frames++;
		Prof.SumDt += DeltaTime;
		Prof.MaxDtMs = FMath::Max(Prof.MaxDtMs, DtMs);
		if (DtMs > 50.0) Prof.Hitches50++;
		if (DtMs > 100.0) Prof.Hitches100++;
		if (!bStreamed) Prof.UnstreamedFrames++;
		if (Prof.DriveShotsCm.IsValidIndex(Prof.NextDriveShot) && Prof.Travelled >= Prof.DriveShotsCm[Prof.NextDriveShot])
		{
			Screenshot(FString::Printf(TEXT("drive_%dm"), (int32)(Prof.DriveShotsCm[Prof.NextDriveShot] / 100.0)));
			Prof.NextDriveShot++;
		}
		Prof.PeakRssMb = FMath::Max(Prof.PeakRssMb, RssMb);
		if (Prof.Travelled >= Prof.RouteDist.Last())
		{
			UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] PROFILE DRIVE %s: %.1f km in %.1f s, frames=%lld avg=%.1f ms max=%.1f ms hitches>50ms=%d >100ms=%d unstreamed_frames=%lld peak_rss=%.0f MB"),
				*Prof.Name, Prof.RouteDist.Last() / 100000.0, Prof.SumDt, Prof.Frames, Prof.Frames ? 1000.0 * Prof.SumDt / Prof.Frames : 0.0, Prof.MaxDtMs, Prof.Hitches50, Prof.Hitches100, Prof.UnstreamedFrames, Prof.PeakRssMb);
			if (Prof.Shots.Num() > 0)
			{
				Prof.Phase = 4;
				Prof.PhaseStart = FPlatformTime::Seconds();
				Prof.ShotIndex = -1;
				Prof.bShotSent = true;
				Prof.ShotFrames = 1000;
				return;
			}
			FinishProfile();
			return;
		}
	}
	Prof.Rows.Add(FString::Printf(TEXT("%.3f,%d,%.2f,%.0f,%.0f,%d,%.0f,%d"), Now - GStartTime, Prof.Phase, DeltaTime * 1000.0, Pawn->GetActorLocation().X, Pawn->GetActorLocation().Y, Levels, RssMb, bStreamed ? 1 : 0));
}

void UNZStreamingSubsystem::FinishProfile()
{
	UWorld* W = GetWorld();
	const double AvgMs = Prof.Frames > 0 ? 1000.0 * Prof.SumDt / Prof.Frames : 0.0;
	UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] PROFILE DONE %s: %.1f km in %.1f s, frames=%lld avg=%.1f ms (%.1f fps) max=%.1f ms hitches>50ms=%d >100ms=%d unstreamed_frames=%lld peak_rss=%.0f MB | %s"),
		*Prof.Name, Prof.RouteDist.Last() / 100000.0, Prof.SumDt, Prof.Frames, AvgMs, AvgMs > 0 ? 1000.0 / AvgMs : 0.0, Prof.MaxDtMs, Prof.Hitches50, Prof.Hitches100, Prof.UnstreamedFrames, Prof.PeakRssMb,
		*UNZStreamingLibrary::DescribeLoadedWorld(W));
	if (!Prof.OutCsv.IsEmpty())
	{
		FFileHelper::SaveStringArrayToFile(Prof.Rows, *Prof.OutCsv);
	}
	Prof.bActive = false;
	Prof.Phase = 3;
	if (Prof.bExit)
	{
		FPlatformMisc::RequestExit(false);
	}
}

void UNZStreamingSubsystem::Screenshot(const FString& Name)
{
	if (Prof.ShotDir.IsEmpty()) return;
	const FString Path = Prof.ShotDir / (Prof.ShotPrefix + Name + TEXT(".png"));
	FScreenshotRequest::RequestScreenshot(Path, /*bShowUI*/ true, /*bAddFilenameSuffix*/ false);
	UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] SHOT %s"), *Path);
}

void UNZStreamingSubsystem::TickShots()
{
	UWorld* W = GetWorld();
	APawn* Pawn = UGameplayStatics::GetPlayerPawn(W, 0);
	if (!Pawn) { FinishProfile(); return; }
	Prof.ShotFrames++;
	if (Prof.bShotSent)
	{
		if (Prof.ShotFrames < 12) return;  // let the screenshot write
		Prof.ShotIndex++;
		if (!Prof.Shots.IsValidIndex(Prof.ShotIndex)) { FinishProfile(); return; }
		const FProfile::FShot& Sh = Prof.Shots[Prof.ShotIndex];
		const double T0 = FPlatformTime::Seconds();
		UNZStreamingLibrary::FlushStreamingAt(W, Sh.Loc, 60000.f, 90.f);
		FVector P = Sh.Loc;
		FHitResult Hit;
		FCollisionQueryParams Q(SCENE_QUERY_STAT(NZShotGround), false, Pawn);
		if (W->LineTraceSingleByChannel(Hit, Sh.Loc + FVector(0, 0, 5000), Sh.Loc - FVector(0, 0, 20000), ECC_WorldStatic, Q))
		{
			P = Hit.ImpactPoint;
		}
		Pawn->SetActorLocationAndRotation(P + FVector(0, 0, 12.0), FRotator(0.0, Sh.Yaw, 0.0), false, nullptr, ETeleportType::TeleportPhysics);
		if (APlayerController* PC = UGameplayStatics::GetPlayerController(W, 0)) PC->SetControlRotation(FRotator(-6.0, Sh.Yaw, 0.0));
		UE_LOG(LogNZStreamGuard, Display, TEXT("[NZStreaming] SHOT %s placed at (%.0f, %.0f, %.0f) after %.2f s flush"), *Sh.Name, P.X, P.Y, P.Z, FPlatformTime::Seconds() - T0);
		Prof.bShotSent = false;
		Prof.ShotFrames = 0;
		return;
	}
	if (Prof.ShotFrames >= 90)  // temporal accumulation, auto exposure, grass
	{
		Screenshot(Prof.Shots[Prof.ShotIndex].Name);
		Prof.bShotSent = true;
		Prof.ShotFrames = 0;
	}
}
