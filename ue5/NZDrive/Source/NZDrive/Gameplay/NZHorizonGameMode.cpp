#include "Gameplay/NZHorizonGameMode.h"
#include "Vehicles/NZChaosVehiclePawn.h"
#include "Vehicles/NZVehicleData.h"
#include "UI/NZHorizonHUD.h"
#include "Engine/DirectionalLight.h"
#include "Components/DirectionalLightComponent.h"
#include "Engine/SkyLight.h"
#include "Components/SkyLightComponent.h"
#include "Engine/PointLight.h"
#include "Components/PointLightComponent.h"
#include "Engine/StaticMeshActor.h"
#include "Components/StaticMeshComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/SkeletalMesh.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "EngineUtils.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Misc/Parse.h"
#include "Misc/CommandLine.h"
#include "UnrealClient.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

ANZHorizonGameMode::ANZHorizonGameMode()
{
	PrimaryActorTick.bCanEverTick = true;
	DefaultPawnClass = ANZChaosVehiclePawn::StaticClass();
	HUDClass = ANZHorizonHUD::StaticClass();
}

void ANZHorizonGameMode::BeginPlay()
{
	Super::BeginPlay();
	if (GEngine)
	{
		GEngine->bEnableOnScreenDebugMessages = false;
		GEngine->Exec(GetWorld(), TEXT("DisableAllScreenMessages"));
	}
	GAreScreenMessagesEnabled = false;
	FString QualityOverride;
	if (FParse::Value(FCommandLine::Get(), TEXT("NZQuality="), QualityOverride))
	{
		ApplyQualityPreset(QualityOverride.Equals(TEXT("Showcase"), ESearchCase::IgnoreCase));
	}
	else
	{
		ApplyQualityPreset(false); // Default to Playable 30+ FPS preset on launch
	}

	LoadManifestFromDisk();
	LoadTrafficRoads();
	float TimeOverride = -1.0f;
	if (FParse::Value(FCommandLine::Get(), TEXT("NZTime="), TimeOverride))
	{
		TimeOfDayHours = FMath::Clamp(TimeOverride, 5.5f, 22.5f);
	}
	UpdateSunForTimeOfDay();

	// Guarantee ZERO solid collision on all lake water meshes (Lake Wakatipu & Lake Hayes) so vehicles plunge cleanly into water!
	for (TActorIterator<AStaticMeshActor> It(GetWorld()); It; ++It)
	{
		if (It->GetName().Contains(TEXT("Water")) || It->GetActorLabel().Contains(TEXT("Water")))
		{
			if (UStaticMeshComponent* SMC = It->GetStaticMeshComponent())
			{
				SMC->SetCollisionProfileName(TEXT("NoCollision"));
				SMC->SetCollisionEnabled(ECollisionEnabled::NoCollision);
				SMC->SetCollisionResponseToAllChannels(ECR_Ignore);
			}
		}
	}

	FString CarOverride;
	if (FParse::Value(FCommandLine::Get(), TEXT("NZCar="), CarOverride))
	{
		if (ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
		{
			const int32 ById = FNZCarCatalog::FindIndexById(CarOverride);
			Car->SelectCarByIndex(ById != INDEX_NONE ? ById : FCString::Atoi(*CarOverride));
		}
	}

	FString BatchJsonPath;
	if (FParse::Value(FCommandLine::Get(), TEXT("NZBatchShots="), BatchJsonPath) && !BatchJsonPath.IsEmpty())
	{
		LoadBatchShots(BatchJsonPath);
		if (BatchShots.Num() > 0)
		{
			BeginNextBatchShot();
			return;
		}
		// A capture run must never idle forever: no shots loaded -> exit non-zero immediately.
		UE_LOG(LogTemp, Error, TEXT("[NZDrive] BATCH FAILED: no shots loaded from '%s' (use an absolute path). Exiting with code 3."), *BatchJsonPath);
		FPlatformMisc::RequestExitWithStatus(false, 3);
		return;
	}

	FParse::Value(FCommandLine::Get(), TEXT("NZScreenshot="), AutoCapturePath);
	FParse::Value(FCommandLine::Get(), TEXT("NZWaterShot="), WaterShotPath);
	bPhysicsTestActive = FParse::Param(FCommandLine::Get(), TEXT("NZPhysicsTest"));
	int32 SpawnOverride = -1;
	FString TeleportOverride;
	if (FParse::Value(FCommandLine::Get(), TEXT("NZTeleport="), TeleportOverride))
	{
		TeleportOverride.ReplaceInline(TEXT("/"), TEXT(","));
		TeleportOverride.ReplaceInline(TEXT("|"), TEXT(","));
		TeleportOverride.ReplaceInline(TEXT(":"), TEXT(","));
		TArray<FString> Parts;
		TeleportOverride.ParseIntoArray(Parts, TEXT(","));
		if (Parts.Num() >= 4)
		{
			if (ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
			{
				const FVector BaseLoc(FCString::Atof(*Parts[0]), FCString::Atof(*Parts[1]), FCString::Atof(*Parts[2]));
				const float TargetYaw = FCString::Atof(*Parts[3]);
				float LaneOffCm = 110.0f;
				FParse::Value(FCommandLine::Get(), TEXT("NZLaneOffset="), LaneOffCm);
				const float YawRad = FMath::DegreesToRadians(TargetYaw);
				const FVector LeftOffset(FMath::Sin(YawRad) * LaneOffCm, -FMath::Cos(YawRad) * LaneOffCm, 0.0f);
				const FVector TargetLoc = BaseLoc + LeftOffset;
				UE_LOG(LogTemp, Display, TEXT("[NZDrive] NZTeleport applied (offset=%.0fcm): (%.1f, %.1f, %.1f) Yaw=%.1f"), LaneOffCm, TargetLoc.X, TargetLoc.Y, TargetLoc.Z, TargetYaw);
				Car->TeleportToLocation(TargetLoc, TargetYaw);
				ChainPoints = 0.0f;
				ChainMultiplier = 1.0f;
				ChainLabel.Empty();
			}
		}
		else
		{
			UE_LOG(LogTemp, Warning, TEXT("[NZDrive] NZTeleport parse failed (got '%s', parts=%d)"), *TeleportOverride, Parts.Num());
		}
	}
	else if (FParse::Value(FCommandLine::Get(), TEXT("NZSpawn="), SpawnOverride))
	{
		FastTravelToSpot(SpawnOverride);
	}
	else if (bPhysicsTestActive)
	{
		FastTravelToSpot(2); // Start straight launch + slalom + ABS test on McDonnell Rd straightaway!
	}
	int32 CamOverride = -1;
	if (FParse::Value(FCommandLine::Get(), TEXT("NZCam="), CamOverride))
	{
		if (ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
		{
			Car->CameraMode = FMath::Clamp(CamOverride, 0, 7);
			Car->SnapCameraInstant();
		}
	}
	if (ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
	{
		RepopulateAITrafficAround(Car->GetActorLocation());
		RefreshDuskStreetlights(Car->GetActorLocation());
		if (TimeOfDayHours >= 18.2f || TimeOfDayHours <= 6.8f)
		{
			Car->SetHeadlights(true);
		}
	}
	if (AutoCapturePath.IsEmpty())
	{
		PushBanner(
			TEXT("QUEENSTOWN  |  SOUTHERN ALPS, NEW ZEALAND"),
			TEXT("G: GARAGE   [ / ]: SWAP CAR   C: PAINT   V: CAMERA   F8: SHOWCASE/PLAYABLE   T: TIME")
		);
	}
}

void ANZHorizonGameMode::LoadManifestFromDisk()
{
	const FString ManifestPath = FPaths::ProjectContentDir() / TEXT("NZData/map_manifest.json");
	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *ManifestPath))
	{
		return;
	}

	TSharedPtr<FJsonObject> Root;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid())
	{
		return;
	}

	const TArray<TSharedPtr<FJsonValue>>* SpawnsJson = nullptr;
	if (Root->TryGetArrayField(TEXT("spawn_points"), SpawnsJson))
	{
		for (const TSharedPtr<FJsonValue>& Val : *SpawnsJson)
		{
			const TSharedPtr<FJsonObject> Obj = Val->AsObject();
			if (!Obj.IsValid()) continue;
			FNZSpawnSpot Spot;
			Spot.Name = Obj->GetStringField(TEXT("name"));
			Spot.Description = Obj->GetStringField(TEXT("description"));
			Spot.YawDeg = static_cast<float>(Obj->GetNumberField(TEXT("yaw_deg")));
			const TArray<TSharedPtr<FJsonValue>>& Loc = Obj->GetArrayField(TEXT("location_cm"));
			if (Loc.Num() == 3)
			{
				Spot.LocationCm = FVector(Loc[0]->AsNumber(), Loc[1]->AsNumber(), Loc[2]->AsNumber());
			}
			SpawnSpots.Add(MoveTemp(Spot));
		}
	}

	const TArray<TSharedPtr<FJsonValue>>* ZonesJson = nullptr;
	if (Root->TryGetArrayField(TEXT("festival_zones"), ZonesJson))
	{
		for (const TSharedPtr<FJsonValue>& Val : *ZonesJson)
		{
			const TSharedPtr<FJsonObject> Obj = Val->AsObject();
			if (!Obj.IsValid()) continue;
			FNZFestivalZone Z;
			Z.Name = Obj->GetStringField(TEXT("name"));
			Z.Kind = Obj->GetStringField(TEXT("kind"));
			const TArray<TSharedPtr<FJsonValue>>& Start = Obj->GetArrayField(TEXT("start_cm"));
			if (Start.Num() == 3)
			{
				Z.StartCm = FVector(Start[0]->AsNumber(), Start[1]->AsNumber(), Start[2]->AsNumber());
			}
			const TArray<TSharedPtr<FJsonValue>>& Stars = Obj->GetArrayField(TEXT("star_targets"));
			if (Stars.Num() >= 3)
			{
				Z.StarTargets = {
					static_cast<float>(Stars[0]->AsNumber()),
					static_cast<float>(Stars[1]->AsNumber()),
					static_cast<float>(Stars[2]->AsNumber())
				};
			}
			FestivalZones.Add(MoveTemp(Z));
		}
	}
}

void ANZHorizonGameMode::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	TickAITraffic(DeltaSeconds);

	// Multi-shot batch runner (-NZBatchShots=/path/to/batch.json)
	if (BatchShots.IsValidIndex(BatchIndex))
	{
		const FNZBatchShot& Shot = BatchShots[BatchIndex];
		ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0));
		++BatchFrames;
		// Per-shot watchdog: a shot that has not captured (or whose screenshot never completed) ends the run non-zero.
		if ((!bBatchCaptureSent && BatchFrames > 700) || (bBatchCaptureSent && BatchPostCaptureFrames > 240))
		{
			UE_LOG(LogTemp, Error, TEXT("[NZDrive] BATCH SHOT TIMEOUT on shot %d (%s) after %d frames (capture sent=%d). Exiting with code 5."),
				BatchIndex, *Shot.OutputPath, BatchFrames, bBatchCaptureSent ? 1 : 0);
			FPlatformMisc::RequestExitWithStatus(false, 5);
			BatchShots.Reset();
			return;
		}
		const float ClampedDt = FMath::Min(DeltaSeconds, 0.05f);
		BatchShotTimer += ClampedDt;

		// Motion shot: the car is driven by the autopilot along the real road (real Chaos physics, no velocity forcing)
		if (Shot.CruiseKph > 1.0f && Car && !bBatchCaptureSent && bAutopilotActive)
		{
			TickAutopilot(Car, DeltaSeconds, Shot.CruiseKph);
		}
		else if (Car && !bBatchCaptureSent)
		{
			// Stationary shots: parked on the handbrake (no roll-away on slopes); no foot brake -> every lamp off in daylight.
			Car->SetAutomatedControls(0.0f, 0.0f, 0.0f, true);
		}

		// Sample steady-state FPS after streaming & TSR warmup
		const int32 WarmupFrames = Shot.bUseShowcase ? (Shot.CruiseKph > 1.0f ? 40 : 60) : 45;
		const int32 ReadyFrames  = Shot.bUseShowcase ? (Shot.CruiseKph > 1.0f ? 68 : 95) : 85;
		if (BatchFrames >= WarmupFrames && BatchFrames < ReadyFrames && DeltaSeconds > 0.0001f)
		{
			++BatchSampleFrames;
			BatchSampleSec += DeltaSeconds;
		}

		bool bMotionReady = (Shot.CruiseKph <= 1.0f);
		if (!bMotionReady && Car)
		{
			const FRotator R = Car->GetActorRotation();
			const bool bOnLane = FMath::Abs(AutopilotLatErrCm) < 70.0f && FMath::Abs(R.Roll) < 5.0f && FMath::Abs(R.Pitch) < 9.0f && Car->GetWheelsOnGround() >= 3;
			bMotionReady = (bOnLane && Car->GetSpeedKph() >= FMath::Min(120.0f, Shot.CruiseKph * 0.95f)) || BatchFrames >= 420;
		}

		if (!bBatchCaptureSent && BatchFrames >= ReadyFrames && bMotionReady)
		{
			bBatchCaptureSent = true;
			BatchPostCaptureFrames = 0;
			const double AvgFps = (BatchSampleSec > 0.01) ? (BatchSampleFrames / BatchSampleSec) : 0.0;
			const float LiveKph = Car ? Car->GetSpeedKph() : 0.0f;
			UE_LOG(LogTemp, Display, TEXT("[NZDrive] PERF BENCHMARK [%s]: %.1f FPS avg (%.2f ms/frame over %d frames, Speed=%.1f kph) -> %s"),
				Shot.bUseShowcase ? TEXT("Showcase") : TEXT("Playable"),
				AvgFps, (AvgFps > 0.0) ? (1000.0 / AvgFps) : 0.0, BatchSampleFrames, LiveKph, *Shot.OutputPath);
			if (Car)
			{
				float RoadDist = 0.0f;
				const FString RoadName = NearestRoadName(Car->GetActorLocation(), &RoadDist);
				const FRotator R = Car->GetActorRotation();
				UE_LOG(LogTemp, Display, TEXT("[NZDrive] CAPTURE STATE rpm=%.0f gear=%d car=%s road='%s' (%.1f m) loc=(%.0f,%.0f,%.0f) yaw=%.1f roll=%.1f pitch=%.1f wheelsOnGround=%d laneErr=%.0fcm frames=%d headlights=%d"),
					Car->GetEngineRPM(), Car->GetCurrentGear(),
					*Car->GetActiveCarSpec().Id, *RoadName, RoadDist * 0.01f, Car->GetActorLocation().X, Car->GetActorLocation().Y, Car->GetActorLocation().Z,
					R.Yaw, R.Roll, R.Pitch, Car->GetWheelsOnGround(), Shot.CruiseKph > 1.0f ? AutopilotLatErrCm : 0.0f, BatchFrames, Car->bHeadlightsOn ? 1 : 0);
			}
			FScreenshotRequest::RequestScreenshot(Shot.OutputPath, true, false);
		}
		else if (bBatchCaptureSent)
		{
			++BatchPostCaptureFrames;
			if (BatchPostCaptureFrames >= 8)
			{
				BeginNextBatchShot();
			}
		}
		return;
	}

	// Optional automated screenshot after full streaming & TSR convergence (-NZScreenshot=/path.png) + real FPS telemetry!
	if (!AutoCapturePath.IsEmpty())
	{
		static int32 TotalFrames = 0;
		static int32 SampleFrames = 0;
		static double SampleTimeSec = 0.0;
		++TotalFrames;
		const float ClampedDt = FMath::Min(DeltaSeconds, 0.05f);
		const int32 WarmupF = bShowcaseQualityActive ? 60 : 45;
		const int32 TargetF = bShowcaseQualityActive ? 95 : 85;
		if (TotalFrames >= WarmupF && TotalFrames < TargetF && DeltaSeconds > 0.0001f)
		{
			++SampleFrames;
			SampleTimeSec += DeltaSeconds;
		}
		AutoCaptureTimer += ClampedDt;
		if (!bCaptureRequested && TotalFrames >= TargetF && AutoCaptureTimer >= 3.4f)
		{
			bCaptureRequested = true;
			const double AvgFps = (SampleTimeSec > 0.01) ? (SampleFrames / SampleTimeSec) : 0.0;
			UE_LOG(LogTemp, Display, TEXT("[NZDrive] PERF BENCHMARK [%s]: %.1f FPS avg (%.2f ms/frame over %d frames) -> %s"),
				bShowcaseQualityActive ? TEXT("Showcase") : TEXT("Playable"),
				AvgFps, (AvgFps > 0.0) ? (1000.0 / AvgFps) : 0.0, SampleFrames, *AutoCapturePath);
			FScreenshotRequest::RequestScreenshot(AutoCapturePath, true, false);
		}
		else if (bCaptureRequested && AutoCaptureTimer >= 4.2f)
		{
			FGenericPlatformMisc::RequestExit(false);
		}
	}

	if (BannerTimer > 0.0f)
	{
		BannerTimer = FMath::Max(0.0f, BannerTimer - DeltaSeconds);
	}
	if (ZoneCooldown > 0.0f)
	{
		ZoneCooldown = FMath::Max(0.0f, ZoneCooldown - DeltaSeconds);
	}

	ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0));
	if (!Car) return;

	// Automated 4-Stage Chaos Vehicle Handling & Lake Wakatipu Buoyancy Verification (-NZPhysicsTest)
	if (bPhysicsTestActive)
	{
		// Track real simulated physics time (capped at Chaos MaxPhysicsDeltaTime 0.0333s) so stages match real seconds!
		PhysicsTestTime += FMath::Min(DeltaSeconds, 0.0333f);
		const float Kph = Car->GetSpeedKph();
		const float Slip = Car->GetSlipAngleDeg();
		const float Roll = FMath::Abs(Car->GetActorRotation().Roll);
		const float WDepth = Car->GetWaterDepthCm();
		const int32 Gear = Car->GetCurrentGear();

		TestPeakSpeedKph = FMath::Max(TestPeakSpeedKph, Kph);
		TestMaxSlipDeg = FMath::Max(TestMaxSlipDeg, Slip);
		TestMaxRollDeg = FMath::Max(TestMaxRollDeg, Roll);
		TestMaxGear = FMath::Max(TestMaxGear, Gear);
		if (WDepth > TestMaxWaterDepthCm) TestMaxWaterDepthCm = WDepth;

		if (PhysicsTestTime < 0.25f)
		{
			TestLaunchYawDeg = Car->GetActorRotation().Yaw;
			Car->SetAutomatedControls(0.0f, 0.0f, 0.0f, false);
		}
		else if (PhysicsTestTime < 4.25f)
		{
			// Stage 1: 4.0s full-throttle straight launch (verify 0->150+ kph, smooth upshifts, laser-straight tracking!)
			Car->SetAutomatedControls(1.0f, 0.0f, 0.0f, false);
			const float YawDiff = FMath::Abs(FMath::FindDeltaAngleDegrees(TestLaunchYawDeg, Car->GetActorRotation().Yaw));
			TestMaxStraightDriftDeg = FMath::Max(TestMaxStraightDriftDeg, YawDiff);
		}
		else if (PhysicsTestTime < 5.45f)
		{
			// Stage 2A: High-speed right slalom turn-in
			Car->SetAutomatedControls(0.45f, 0.0f, 0.50f, false);
		}
		else if (PhysicsTestTime < 6.65f)
		{
			// Stage 2B: Counter-turn left slalom recovery
			Car->SetAutomatedControls(0.45f, 0.0f, -0.50f, false);
		}
		else if (PhysicsTestTime < 9.2f)
		{
			// Stage 3: Full ABS emergency braking to halt
			Car->SetAutomatedControls(0.0f, 1.0f, 0.0f, false);
		}
		else if (PhysicsTestTime < 20.5f)
		{
			// Stage 4: Aim off Frankton Rd Lakeside straight into Lake Wakatipu!
			if (!bMovedToLakeStage)
			{
				bMovedToLakeStage = true;
				UE_LOG(LogTemp, Log, TEXT("[NZDrive] PHYSICS STAGE 1-3 RESULT: PeakSpeed=%.1f kph | MaxGear=%d | StraightYawDrift=%.1f deg | MaxSlip=%.1f deg | MaxRoll=%.1f deg | PostBrakeSpeed=%.1f kph"),
					TestPeakSpeedKph, TestMaxGear, TestMaxStraightDriftDeg, TestMaxSlipDeg, TestMaxRollDeg, Kph);
				if (SpawnSpots.Num() > 0)
				{
					// Yaw + 88 deg points perpendicular South straight down the grassy slope into deep Lake Wakatipu!
					Car->TeleportToLocation(SpawnSpots[0].LocationCm, SpawnSpots[0].YawDeg + 88.0f);
				}
			}
			const float TStage = PhysicsTestTime - 9.2f;
			if (TStage < 5.5f)
			{
				Car->SetAutomatedControls(0.65f, 0.0f, 0.0f, false); // Smooth 65% throttle plunge straight into deep Lake Wakatipu!
			}
			else
			{
				Car->SetAutomatedControls(0.0f, 0.0f, 0.0f, false); // Float & bob until WATER HAZARD recovery!
			}

			static float NextWaterLogT = 0.0f;
			if (TStage >= NextWaterLogT)
			{
				NextWaterLogT = TStage + 0.75f;
				const FVector CL = Car->GetActorLocation();
				FHitResult UnderHit;
				FCollisionQueryParams HP;
				HP.AddIgnoredActor(Car);
				FString HitName = TEXT("NONE");
				float HitZ = 0.0f;
				if (GetWorld()->LineTraceSingleByChannel(UnderHit, CL + FVector(0, 0, 200.f), CL - FVector(0, 0, 1500.f), ECC_WorldStatic, HP))
				{
					HitName = UnderHit.GetActor() ? UnderHit.GetActor()->GetActorLabel() : TEXT("NULL");
					HitZ = UnderHit.ImpactPoint.Z;
				}
				UE_LOG(LogTemp, Log, TEXT("[NZDrive] WATER TRACE t=%.1fs Loc=(%.0f,%.0f,%.1f) Spd=%.1f WDepth=%.1f Under=%s(Z=%.1f)"),
					TStage, CL.X, CL.Y, CL.Z, Kph, WDepth, *HitName, HitZ);
			}

			if (Car->IsInWater() && WDepth > 58.0f && !bWaterShotTaken && !WaterShotPath.IsEmpty())
			{
				bWaterShotTaken = true;
				Car->CameraMode = 3; // Clean open-water 3/4 lakeside view (ZERO hillside grass clipping lens!)
				FScreenshotRequest::RequestScreenshot(WaterShotPath, true, false);
				UE_LOG(LogTemp, Log, TEXT("[NZDrive] WATER PHYSICS LIVE: CarZ=%.1f cm | WaterDepth=%.1f cm | Speed=%.1f kph -> Capturing %s"),
					Car->GetActorLocation().Z, WDepth, Kph, *WaterShotPath);
			}
			float WZ = 0.0f;
			if (TestMaxWaterDepthCm > 85.0f && !Car->IsInWater() && !(ANZChaosVehiclePawn::GetWaterSurfaceZ(Car->GetActorLocation(), WZ) && Car->GetActorLocation().Z < WZ + 200.0f))
			{
				bTestWaterRecovered = true;
			}
		}
		else if (PhysicsTestTime < 24.8f)
		{
			// Stage 5: Live Civil-Engineering Drive-Through across User Image 1 & 2's exact Frankton Y-Split -> Frankton Roundabout!
			static bool bMovedToCivilStage = false;
			static FVector CivilStartLoc = FVector::ZeroVector;
			static float CivilPeakKph = 0.0f;
			static float CivilMaxPitchDeg = 0.0f;
			static float CivilMaxRollDeg = 0.0f;
			if (!bMovedToCivilStage)
			{
				bMovedToCivilStage = true;
				Car->TeleportToLocation(FVector(-327500.0f, 253300.0f, 35520.0f), -6.0f);
				CivilStartLoc = Car->GetActorLocation();
			}
			const float TCivil = PhysicsTestTime - 20.5f;
			if (TCivil < 0.35f)
			{
				Car->SetAutomatedControls(0.0f, 0.0f, 0.0f, false);
			}
			else
			{
				Car->SetAutomatedControls(0.55f, 0.0f, 0.0f, false);
				CivilPeakKph = FMath::Max(CivilPeakKph, Kph);
				CivilMaxPitchDeg = FMath::Max(CivilMaxPitchDeg, FMath::Abs(Car->GetActorRotation().Pitch));
				CivilMaxRollDeg = FMath::Max(CivilMaxRollDeg, FMath::Abs(Car->GetActorRotation().Roll));
			}
			if (TCivil >= 4.2f)
			{
				const float DistM = FVector::Dist2D(CivilStartLoc, Car->GetActorLocation()) * 0.01f;
				const bool bCivilPass = (CivilPeakKph >= 55.0f && DistM >= 35.0f && CivilMaxPitchDeg < 12.0f);
				UE_LOG(LogTemp, Log, TEXT("[NZDrive] CIVIL DRIVE-THROUGH (Frankton Y-Split): %s | PeakSpeed=%.1f kph | Dist=%.1f m | MaxPitch=%.1f deg | MaxRoll=%.1f deg"),
					bCivilPass ? TEXT("PASS") : TEXT("FAIL"), CivilPeakKph, DistM, CivilMaxPitchDeg, CivilMaxRollDeg);
			}
		}
		else
		{
			UE_LOG(LogTemp, Log, TEXT("[NZDrive] PHYSICS TEST SUMMARY: PeakSpeed=%.1f kph | MaxGear=%d | MaxSlip=%.1f deg | MaxRoll=%.1f deg | MaxWaterDepth=%.1f cm | WaterRecovered=%s"),
				TestPeakSpeedKph, TestMaxGear, TestMaxSlipDeg, TestMaxRollDeg, TestMaxWaterDepthCm, bTestWaterRecovered ? TEXT("YES") : TEXT("NO"));
			FGenericPlatformMisc::RequestExit(false);
		}
	}

	const float SpeedKph = Car->GetSpeedKph();
	const float SlipDeg = Car->GetSlipAngleDeg();

	// Forza Horizon Skill Score Chain
	float Earned = 0.0f;
	if (!Car->IsAirborne() && SlipDeg > 11.0f && SpeedKph > 35.0f)
	{
		Earned = (SlipDeg * 24.0f + SpeedKph * 4.5f) * DeltaSeconds;
		ChainLabel = (SlipDeg > 28.0f) ? TEXT("ULTIMATE DRIFT") : TEXT("GREAT DRIFT");
	}
	else if (Car->IsAirborne() && SpeedKph > 25.0f)
	{
		Earned = 1500.0f * DeltaSeconds;
		ChainLabel = TEXT("ALPINE AIRTIME");
	}
	else if (SpeedKph > 195.0f)
	{
		Earned = (SpeedKph - 160.0f) * 14.0f * DeltaSeconds;
		ChainLabel = (SpeedKph > 280.0f) ? TEXT("ULTIMATE SPEED") : TEXT("HIGH SPEED");
	}

	if (Earned > 0.0f)
	{
		ChainPoints += Earned;
		ChainMultiplier = FMath::Min(5.0f, 1.0f + ChainPoints / 2500.0f);
		ChainBankTimer = 3.2f;
	}
	else if (ChainPoints > 0.0f)
	{
		ChainBankTimer -= DeltaSeconds;
		if (ChainBankTimer <= 0.0f)
		{
			TotalSkillScore += FMath::RoundToInt64(ChainPoints * ChainMultiplier);
			ChainPoints = 0.0f;
			ChainMultiplier = 1.0f;
			ChainLabel.Empty();
		}
	}

	// Speed Trap trigger check
	if (ZoneCooldown <= 0.0f)
	{
		const FVector CarLoc = Car->GetActorLocation();
		for (const FNZFestivalZone& Z : FestivalZones)
		{
			if (FVector::Dist2D(CarLoc, Z.StartCm) < 2400.0f && SpeedKph > 40.0f)
			{
				if (Z.Kind == TEXT("SpeedTrap"))
				{
					int32 Stars = (SpeedKph >= Z.StarTargets[2]) ? 3 : (SpeedKph >= Z.StarTargets[1]) ? 2 : (SpeedKph >= Z.StarTargets[0]) ? 1 : 0;
					TotalSkillScore += FMath::RoundToInt64(SpeedKph * 30.0f);
					ZoneCooldown = 10.0f;
					PushBanner(
						FString::Printf(TEXT("%s: %.0f KPH!"), *Z.Name, SpeedKph),
						FString::Printf(TEXT("%d / 3 STARS  |  3-STAR TARGET: %.0f KPH"), Stars, Z.StarTargets[2])
					);
					break;
				}
			}
		}
	}
}

void ANZHorizonGameMode::PushBanner(const FString& Title, const FString& Subtitle)
{
	if (!AutoCapturePath.IsEmpty()) return;
	BannerTitle = Title;
	BannerSubtitle = Subtitle;
	BannerTimer = 5.0f;
}

void ANZHorizonGameMode::ToggleGarageUI()
{
	bGarageOpen = !bGarageOpen;
	if (bGarageOpen) bFastTravelOpen = false;
}

void ANZHorizonGameMode::ToggleFastTravelUI()
{
	bFastTravelOpen = !bFastTravelOpen;
	if (bFastTravelOpen) bGarageOpen = false;
}

void ANZHorizonGameMode::TogglePhotoMode()
{
	bPhotoModeActive = !bPhotoModeActive;
	if (bPhotoModeActive)
	{
		bPrePhotoShowcaseState = bShowcaseQualityActive;
		ApplyQualityPreset(true); // Photo Mode automatically engages Showcase quality preset!
	}
	else
	{
		ApplyQualityPreset(bPrePhotoShowcaseState);
	}
	UGameplayStatics::SetGamePaused(this, bPhotoModeActive);
}

void ANZHorizonGameMode::ApplyQualityPreset(bool bShowcase)
{
	bShowcaseQualityActive = bShowcase;
	if (!GEngine || !GetWorld()) return;

	auto ExecCvar = [this](const TCHAR* Cmd)
	{
		GEngine->Exec(GetWorld(), Cmd);
	};

	if (bShowcase)
	{
		// SHOWCASE PRESET: Maximum in-game visual quality (Lumen GI + Lumen Reflections + 4x2048px Shadows + ContactShadows + Nanite 1px + Full-Res Clouds + TSR!)
		ExecCvar(TEXT("r.DynamicGlobalIlluminationMethod 1"));
		ExecCvar(TEXT("r.ReflectionMethod 1"));
		ExecCvar(TEXT("r.Lumen.DiffuseIndirect.Allow 1"));
		ExecCvar(TEXT("r.Lumen.Reflections.Allow 1"));
		ExecCvar(TEXT("r.Lumen.Reflections.SmoothBias 0.75"));
		ExecCvar(TEXT("r.Lumen.Reflections.MaxRoughnessToTrace 0.65"));
		ExecCvar(TEXT("r.Lumen.Reflections.ScreenTraces 1"));
		ExecCvar(TEXT("r.Shadow.Virtual.Enable 0"));
		ExecCvar(TEXT("r.Shadow.CSM.MaxCascades 4"));
		ExecCvar(TEXT("r.Shadow.MaxCSMResolution 2048"));
		ExecCvar(TEXT("r.Shadow.MaxResolution 2048"));
		ExecCvar(TEXT("r.Shadow.RadiusThreshold 0.005"));
		ExecCvar(TEXT("r.ContactShadows 1"));
		ExecCvar(TEXT("r.Nanite.MaxPixelsPerEdge 1.0"));
		ExecCvar(TEXT("r.VolumetricCloud.RenderTarget.Mode 0"));
		ExecCvar(TEXT("r.VolumetricCloud.ViewRaySampleMaxCount 48"));
		ExecCvar(TEXT("r.VolumetricCloud.SampleMinCount 16"));
		ExecCvar(TEXT("r.VolumetricCloud.Shadow.ViewRaySampleMaxCount 8"));
		ExecCvar(TEXT("r.AntiAliasingMethod 4"));
		ExecCvar(TEXT("r.ScreenPercentage 100"));
		ExecCvar(TEXT("r.AmbientOcclusion.HalfRes 0"));
		ExecCvar(TEXT("r.AmbientOcclusionLevels 2"));
		ExecCvar(TEXT("r.SSR.Quality 4"));
		ExecCvar(TEXT("r.SSR.MaxRoughness 0.50"));
		UE_LOG(LogTemp, Display, TEXT("[NZDrive] Quality Preset -> SHOWCASE (Lumen GI/Refl, 4x2048 CSM + ContactShadows, Nanite 1.0px, Full-Res Clouds, TSR)"));
	}
	else
	{
		// PLAYABLE PRESET: Smooth 35+ FPS at 1080p on Radeon 760M integrated graphics (82% TSR/TAA upscaling + lean shadows/SSR)
		ExecCvar(TEXT("r.DynamicGlobalIlluminationMethod 0"));
		ExecCvar(TEXT("r.ReflectionMethod 2"));
		ExecCvar(TEXT("r.Shadow.Virtual.Enable 0"));
		ExecCvar(TEXT("r.Shadow.CSM.MaxCascades 2"));
		ExecCvar(TEXT("r.Shadow.MaxCSMResolution 1024"));
		ExecCvar(TEXT("r.Shadow.MaxResolution 1024"));
		ExecCvar(TEXT("r.Shadow.RadiusThreshold 0.016"));
		ExecCvar(TEXT("r.ContactShadows 0"));
		ExecCvar(TEXT("r.Nanite.MaxPixelsPerEdge 3.2"));
		ExecCvar(TEXT("r.VolumetricCloud.RenderTarget.Mode 2"));
		ExecCvar(TEXT("r.VolumetricCloud.ViewRaySampleMaxCount 14"));
		ExecCvar(TEXT("r.VolumetricCloud.SampleMinCount 6"));
		ExecCvar(TEXT("r.VolumetricCloud.Shadow.ViewRaySampleMaxCount 4"));
		ExecCvar(TEXT("r.AntiAliasingMethod 2"));
		ExecCvar(TEXT("r.ScreenPercentage 82"));
		ExecCvar(TEXT("r.AmbientOcclusion.HalfRes 1"));
		ExecCvar(TEXT("r.AmbientOcclusionLevels 1"));
		ExecCvar(TEXT("r.SSR.Quality 1"));
		ExecCvar(TEXT("r.SSR.MaxRoughness 0.20"));
		UE_LOG(LogTemp, Display, TEXT("[NZDrive] Quality Preset -> PLAYABLE (35+ FPS 1080p)"));
	}
}

void ANZHorizonGameMode::ToggleQualityPreset()
{
	ApplyQualityPreset(!bShowcaseQualityActive);
	PushBanner(
		bShowcaseQualityActive ? TEXT("GRAPHICS PRESET: SHOWCASE") : TEXT("GRAPHICS PRESET: PLAYABLE"),
		bShowcaseQualityActive ? TEXT("Lumen GI + Reflections, Nanite 1px, High-Res Shadows, TSR") : TEXT("Optimized for 30+ FPS at 1080p")
	);
}

void ANZHorizonGameMode::CycleTimeOfDayPreset()
{
	static const float Presets[] = { 7.5f, 11.5f, 16.55f, 17.4f, 19.8f };
	float Next = Presets[0];
	for (float H : Presets)
	{
		if (H > TimeOfDayHours + 0.4f)
		{
			Next = H;
			break;
		}
	}
	TimeOfDayHours = Next;
	UpdateSunForTimeOfDay();
}

void ANZHorizonGameMode::UpdateSunForTimeOfDay()
{
	// Southern Hemisphere solar arc (Queenstown lat -45.03°):
	// Default 16.55h -> crisp golden late-afternoon raking light (Pitch ~ -18.5°, Yaw ~ -156° -> rich terrain/building/car relief!)
	// Golden Hour 17.4h -> dramatic low warm sun (Pitch ~ -8.0°, Temp 3800K!)
	// Dusk 19.8h -> blue-hour twilight just after sunset (Pitch ~ -2.5°, dim warm horizon, headlights & QLDC streetlights on!)
	float PitchDeg = -18.5f;
	float YawDeg = -152.0f;
	float SunIntensity = 15.0f;
	float SunTempK = 5150.0f;
	float SkyIntensity = 1.05f;

	if (TimeOfDayHours >= 18.4f || TimeOfDayHours <= 6.2f)
	{
		// Blue-hour alpine dusk
		PitchDeg = -2.8f;
		YawDeg = -168.0f;
		SunIntensity = 1.6f;
		SunTempK = 3100.0f;
		SkyIntensity = 0.48f;
	}
	else if (TimeOfDayHours >= 17.0f)
	{
		// Golden hour
		const float T = FMath::Clamp((TimeOfDayHours - 17.0f) / 1.2f, 0.0f, 1.0f);
		PitchDeg = FMath::Lerp(-13.5f, -5.2f, T);
		YawDeg = FMath::Lerp(-156.0f, -165.0f, T);
		SunIntensity = FMath::Lerp(13.5f, 8.5f, T);
		SunTempK = FMath::Lerp(4400.0f, 3450.0f, T);
		SkyIntensity = FMath::Lerp(0.95f, 0.72f, T);
	}
	else
	{
		const float Angle = ((TimeOfDayHours - 6.0f) / 12.0f) * PI;
		PitchDeg = -FMath::RadiansToDegrees(FMath::Asin(FMath::Clamp(FMath::Sin(Angle) * 0.72f, 0.12f, 0.92f)));
		YawDeg = -90.0f + FMath::Cos(Angle) * 72.0f;
		// Keep default 16.55h at optimal raking cross-light
		if (FMath::Abs(TimeOfDayHours - 16.55f) < 0.05f)
		{
			PitchDeg = -18.5f;
			YawDeg = -148.0f;
			SunIntensity = 15.2f;
			SunTempK = 5100.0f;
		}
	}

	for (TActorIterator<ADirectionalLight> It(GetWorld()); It; ++It)
	{
		It->SetActorRotation(FRotator(PitchDeg, YawDeg, 0.0f));
		if (UDirectionalLightComponent* DLC = Cast<UDirectionalLightComponent>(It->GetLightComponent()))
		{
			DLC->SetIntensity(SunIntensity);
			DLC->SetUseTemperature(true);
			DLC->SetTemperature(SunTempK);
		}
	}
	for (TActorIterator<ASkyLight> SkyIt(GetWorld()); SkyIt; ++SkyIt)
	{
		if (USkyLightComponent* SLC = SkyIt->GetLightComponent())
		{
			SLC->SetIntensity(SkyIntensity);
			if (bShowcaseQualityActive)
			{
				SLC->SetMobility(EComponentMobility::Movable);
				SLC->SetRealTimeCapture(true);
				SLC->SetRealTimeCaptureEnabled(true);
			}
			SLC->RecaptureSky();
		}
	}
}

void ANZHorizonGameMode::RefreshDuskStreetlights(const FVector& FocusLoc)
{
	for (auto& W : ActiveDuskLights)
	{
		if (AActor* A = W.Get()) A->Destroy();
	}
	ActiveDuskLights.Empty();

	if (TimeOfDayHours < 18.2f && TimeOfDayHours > 6.8f) return;

	if (QldcLampPositions.Num() == 0)
	{
		const FString LampPath = FPaths::ProjectContentDir() / TEXT("NZData/qldc_streetlights.json");
		FString JTxt;
		if (FFileHelper::LoadFileToString(JTxt, *LampPath))
		{
			TSharedPtr<FJsonObject> Root;
			if (FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(JTxt), Root) && Root.IsValid())
			{
				const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
				if (Root->TryGetArrayField(TEXT("lamps"), Arr) && Arr)
				{
					for (const auto& V : *Arr)
					{
						if (auto Obj = V->AsObject())
						{
							QldcLampPositions.Add(FVector(Obj->GetNumberField(TEXT("x")), Obj->GetNumberField(TEXT("y")), Obj->GetNumberField(TEXT("z")) + 840.0));
						}
					}
				}
			}
		}
	}

	struct FDistLamp { float DistSq; FVector Pos; };
	TArray<FDistLamp> Nearby;
	for (const FVector& LP : QldcLampPositions)
	{
		const float D2 = FVector::DistSquared2D(LP, FocusLoc);
		if (D2 < 16000.0f * 16000.0f)
		{
			Nearby.Add({ D2, LP });
		}
	}
	Nearby.Sort([](const FDistLamp& A, const FDistLamp& B) { return A.DistSq < B.DistSq; });
	const int32 MaxLights = FMath::Min(Nearby.Num(), 12);
	for (int32 i = 0; i < MaxLights; ++i)
	{
		FActorSpawnParameters SP;
		SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
		if (APointLight* PL = GetWorld()->SpawnActor<APointLight>(APointLight::StaticClass(), Nearby[i].Pos, FRotator::ZeroRotator, SP))
		{
			if (UPointLightComponent* PLC = PL->PointLightComponent)
			{
				PLC->SetMobility(EComponentMobility::Movable);
				PLC->SetIntensity(95000.0f);
				PLC->SetAttenuationRadius(3200.0f);
				PLC->SetLightColor(FLinearColor(1.0f, 0.78f, 0.48f));
				PLC->SetCastShadows(false);
			}
			ActiveDuskLights.Add(PL);
		}
	}
}

void ANZHorizonGameMode::LoadTrafficRoads()
{
	if (bTrafficLoaded) return;
	bTrafficLoaded = true;
	const FString RoadsPath = FPaths::ProjectContentDir() / TEXT("NZData/roads_ue5.json");
	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *RoadsPath)) return;

	TArray<TSharedPtr<FJsonValue>> RootArr;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(JsonText), RootArr)) return;

	for (const auto& Val : RootArr)
	{
		auto Obj = Val->AsObject();
		if (!Obj.IsValid()) continue;
		const FString Kind = Obj->GetStringField(TEXT("kind"));
		if (Kind != TEXT("Highway") && Kind != TEXT("Secondary") && Kind != TEXT("Tertiary")) continue;
		const TArray<TSharedPtr<FJsonValue>>* PtsJson = nullptr;
		if (!Obj->TryGetArrayField(TEXT("points_cm"), PtsJson) || !PtsJson || PtsJson->Num() < 8) continue;

		FNZTrafficRoad TR;
		float Cum = 0.0f;
		for (int32 i = 0; i < PtsJson->Num(); ++i)
		{
			const auto& P = (*PtsJson)[i]->AsArray();
			if (P.Num() >= 3)
			{
				FVector Pt(P[0]->AsNumber(), P[1]->AsNumber(), P[2]->AsNumber());
				if (TR.Points.Num() > 0) Cum += FVector::Dist2D(TR.Points.Last(), Pt);
				TR.Points.Add(Pt);
				TR.CumDist.Add(Cum);
			}
		}
		TR.TotalLen = Cum;
		if (TR.TotalLen > 12000.0f)
		{
			TrafficRoads.Add(MoveTemp(TR));
		}
	}
}

void ANZHorizonGameMode::RepopulateAITrafficAround(const FVector& FocusLoc)
{
	for (auto& TC : TrafficCars)
	{
		if (AActor* A = TC.Actor.Get()) A->Destroy();
	}
	TrafficCars.Empty();
	if (TrafficRoads.Num() == 0) return;

	USkeletalMesh* SportsSkel = LoadObject<USkeletalMesh>(nullptr, TEXT("/Game/Vehicles/SportsCar/SKM_SportsCar.SKM_SportsCar"));
	if (!SportsSkel) return;

	static const FLinearColor TrafficPaints[] = {
		FLinearColor(0.58f, 0.60f, 0.64f, 1.0f), // Metallic Silver
		FLinearColor(0.82f, 0.84f, 0.85f, 1.0f), // Alpine White
		FLinearColor(0.06f, 0.11f, 0.22f, 1.0f), // Deep Navy
		FLinearColor(0.14f, 0.15f, 0.17f, 1.0f), // Charcoal Slate
		FLinearColor(0.28f, 0.30f, 0.28f, 1.0f), // Forest Grey
	};

	FRandomStream Rng(5353 + FMath::RoundToInt(FocusLoc.X * 0.01f));
	for (int32 rIdx = 0; rIdx < TrafficRoads.Num() && TrafficCars.Num() < 14; ++rIdx)
	{
		const FNZTrafficRoad& TR = TrafficRoads[rIdx];
		// Find sample point on this road closest to FocusLoc
		int32 BestIdx = -1;
		float BestD2 = 42000.0f * 42000.0f;
		for (int32 i = 0; i < TR.Points.Num(); i += 3)
		{
			const float D2 = FVector::DistSquared2D(TR.Points[i], FocusLoc);
			if (D2 < BestD2)
			{
				BestD2 = D2;
				BestIdx = i;
			}
		}
		if (BestIdx < 0) continue;

		// Place 1-2 vehicles on this nearby road, strictly > 45m away from FocusLoc so they read naturally ahead/oncoming without clipping!
		for (int32 k = 0; k < 2 && TrafficCars.Num() < 14; ++k)
		{
			const float OffsetAlong = (k == 0 ? 1.0f : -1.0f) * Rng.FRandRange(5800.0f, 19500.0f);
			const float Dist = FMath::Clamp(TR.CumDist[BestIdx] + OffsetAlong, 800.0f, TR.TotalLen - 800.0f);
			const float DirSign = (k == 0) ? -1.0f : 1.0f; // Mix of oncoming & same-direction traffic!

			FActorSpawnParameters SP;
			SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
			AActor* Veh = GetWorld()->SpawnActor<AActor>(AActor::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, SP);
			if (!Veh) continue;
			USkeletalMeshComponent* SMC = NewObject<USkeletalMeshComponent>(Veh, TEXT("TrafficMesh"));
			SMC->SetSkeletalMesh(SportsSkel);
			SMC->bPauseAnims = true;
			SMC->SetComponentTickEnabled(false);
			SMC->SetCollisionEnabled(ECollisionEnabled::NoCollision);
			SMC->SetCastShadow(true);
			Veh->SetRootComponent(SMC);
			Veh->AddInstanceComponent(SMC);
			SMC->RegisterComponent();

			const FLinearColor PaintCol = TrafficPaints[TrafficCars.Num() % 5];
			for (int32 mi = 0; mi < SMC->GetNumMaterials(); ++mi)
			{
				if (UMaterialInterface* M = SMC->GetMaterial(mi))
				{
					const FString MN = M->GetName().ToLower();
					if (MN.Contains(TEXT("body")) || MN.Contains(TEXT("main")) || MN.Contains(TEXT("paint")))
					{
						if (UMaterialInstanceDynamic* MID = SMC->CreateAndSetMaterialInstanceDynamic(mi))
						{
							MID->SetVectorParameterValue(TEXT("Paint Tint"), PaintCol);
							MID->SetVectorParameterValue(TEXT("PaintColor"), PaintCol);
							MID->SetVectorParameterValue(TEXT("BaseColor"), PaintCol);
						}
					}
				}
			}

			FNZTrafficCar TC;
			TC.Actor = Veh;
			TC.RoadIdx = rIdx;
			TC.DistCm = Dist;
			TC.DirSign = DirSign;
			TC.SpeedCms = Rng.FRandRange(1350.0f, 2150.0f); // 48..77 kph
			TrafficCars.Add(TC);
		}
	}
	TickAITraffic(0.001f); // Snap immediately to road surface!
}

void ANZHorizonGameMode::TickAITraffic(float DeltaSeconds)
{
	if (TrafficCars.Num() == 0) return;
	UWorld* World = GetWorld();
	if (!World) return;
	const APawn* PlayerPawn = UGameplayStatics::GetPlayerPawn(this, 0);
	const FVector PlayerLoc = PlayerPawn ? PlayerPawn->GetActorLocation() : FVector(1e9f);

	FCollisionQueryParams Params(FName(TEXT("TrafficSnap")), false);
	if (PlayerPawn) Params.AddIgnoredActor(PlayerPawn);

	for (FNZTrafficCar& TC : TrafficCars)
	{
		AActor* A = TC.Actor.Get();
		if (!A || !TrafficRoads.IsValidIndex(TC.RoadIdx)) continue;
		const FNZTrafficRoad& TR = TrafficRoads[TC.RoadIdx];
		TC.DistCm += TC.DirSign * TC.SpeedCms * FMath::Min(DeltaSeconds, 0.05f);
		if (TC.DistCm > TR.TotalLen - 400.0f) TC.DistCm = 400.0f;
		if (TC.DistCm < 400.0f) TC.DistCm = TR.TotalLen - 400.0f;

		// Sample polyline position & tangent
		int32 Seg = 0;
		for (int32 i = 0; i + 1 < TR.CumDist.Num(); ++i)
		{
			if (TC.DistCm >= TR.CumDist[i] && TC.DistCm <= TR.CumDist[i + 1]) { Seg = i; break; }
		}
		const float SegLen = FMath::Max(1.0f, TR.CumDist[Seg + 1] - TR.CumDist[Seg]);
		const float Alpha = FMath::Clamp((TC.DistCm - TR.CumDist[Seg]) / SegLen, 0.0f, 1.0f);
		FVector Pos = FMath::Lerp(TR.Points[Seg], TR.Points[Seg + 1], Alpha);
		FVector Dir = (TR.Points[Seg + 1] - TR.Points[Seg]).GetSafeNormal2D() * TC.DirSign;
		if (Dir.IsNearlyZero()) Dir = FVector::ForwardVector;

		// Authentic New Zealand left-hand lane offset (-175cm to the left of direction of travel!)
		const FVector LeftVec(Dir.Y, -Dir.X, 0.0f);
		Pos += LeftVec * 175.0f;

		// Hide/skip if somehow within 28m of player car (never overlap player car!)
		if (FVector::DistSquared2D(Pos, PlayerLoc) < 2800.0f * 2800.0f)
		{
			A->SetActorHiddenInGame(true);
			continue;
		}
		A->SetActorHiddenInGame(false);

		FHitResult Hit;
		if (World->LineTraceSingleByChannel(Hit, FVector(Pos.X, Pos.Y, Pos.Z + 1200.0f), FVector(Pos.X, Pos.Y, Pos.Z - 2500.0f), ECC_WorldStatic, Params))
		{
			Pos.Z = Hit.ImpactPoint.Z + 2.0f;
		}
		const float Yaw = FMath::RadiansToDegrees(FMath::Atan2(Dir.Y, Dir.X));
		A->SetActorLocationAndRotation(Pos, FRotator(0.0f, Yaw, 0.0f));
	}
}

void ANZHorizonGameMode::LoadBatchShots(const FString& JsonPath)
{
	BatchShots.Empty();
	BatchIndex = -1;
	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *JsonPath))
	{
		UE_LOG(LogTemp, Error, TEXT("[NZDrive] Failed to load batch JSON: %s"), *JsonPath);
		return;
	}
	TArray<TSharedPtr<FJsonValue>> Arr;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(JsonText), Arr))
	{
		UE_LOG(LogTemp, Error, TEXT("[NZDrive] Failed to parse batch JSON: %s"), *JsonPath);
		return;
	}
	for (const auto& V : Arr)
	{
		auto Obj = V->AsObject();
		if (!Obj.IsValid()) continue;
		FNZBatchShot S;
		S.OutputPath = Obj->GetStringField(TEXT("output"));
		if (Obj->HasField(TEXT("spawn"))) S.SpawnIdx = FMath::RoundToInt(Obj->GetNumberField(TEXT("spawn")));
		if (Obj->HasField(TEXT("teleport")))
		{
			const auto& TArr = Obj->GetArrayField(TEXT("teleport"));
			if (TArr.Num() >= 4)
			{
				S.bHasTeleport = true;
				S.TeleportLoc = FVector(TArr[0]->AsNumber(), TArr[1]->AsNumber(), TArr[2]->AsNumber());
				S.TeleportYaw = static_cast<float>(TArr[3]->AsNumber());
			}
		}
		if (Obj->HasField(TEXT("lane_offset"))) S.LaneOffsetCm = static_cast<float>(Obj->GetNumberField(TEXT("lane_offset")));
		if (Obj->HasField(TEXT("cam"))) S.CamMode = FMath::RoundToInt(Obj->GetNumberField(TEXT("cam")));
		if (Obj->HasField(TEXT("car")))
		{
			FString CarStr;
			double CarNum = 0.0;
			if (Obj->TryGetNumberField(TEXT("car"), CarNum)) S.CarIdx = FMath::RoundToInt(CarNum);
			else if (Obj->TryGetStringField(TEXT("car"), CarStr)) S.CarId = CarStr;
		}
		if (Obj->HasField(TEXT("car_id"))) S.CarId = Obj->GetStringField(TEXT("car_id"));
		if (Obj->HasField(TEXT("lead_m"))) S.LeadM = static_cast<float>(Obj->GetNumberField(TEXT("lead_m")));
		if (Obj->HasField(TEXT("beam_flip")))
		{
			const auto& BF = Obj->GetArrayField(TEXT("beam_flip"));
			if (BF.Num() >= 2) S.BeamFlip = FVector2D(BF[0]->AsNumber(), BF[1]->AsNumber());
		}
		if (Obj->HasField(TEXT("time"))) S.TimeHours = static_cast<float>(Obj->GetNumberField(TEXT("time")));
		if (Obj->HasField(TEXT("cruise_kph"))) S.CruiseKph = static_cast<float>(Obj->GetNumberField(TEXT("cruise_kph")));
		if (Obj->HasField(TEXT("hide_hud"))) S.bHideHud = Obj->GetBoolField(TEXT("hide_hud"));
		if (Obj->HasField(TEXT("mirrors"))) S.bMirrors = Obj->GetBoolField(TEXT("mirrors"));
		if (Obj->HasField(TEXT("quality")))
		{
			S.bUseShowcase = Obj->GetStringField(TEXT("quality")).Equals(TEXT("Showcase"), ESearchCase::IgnoreCase);
		}
		if (Obj->HasField(TEXT("free_cam")))
		{
			const auto& FArr = Obj->GetArrayField(TEXT("free_cam"));
			if (FArr.Num() >= 5)
			{
				S.bHasFreeCam = true;
				S.FreeCamLoc = FVector(FArr[0]->AsNumber(), FArr[1]->AsNumber(), FArr[2]->AsNumber());
				S.FreeCamRot = FRotator(FArr[3]->AsNumber(), FArr[4]->AsNumber(), 0.0);
				if (FArr.Num() >= 6) S.FreeCamFov = static_cast<float>(FArr[5]->AsNumber());
			}
		}
		BatchShots.Add(MoveTemp(S));
	}
	UE_LOG(LogTemp, Display, TEXT("[NZDrive] Loaded %d batch shots from %s"), BatchShots.Num(), *JsonPath);
}

void ANZHorizonGameMode::BeginNextBatchShot()
{
	++BatchIndex;
	if (!BatchShots.IsValidIndex(BatchIndex))
	{
		UE_LOG(LogTemp, Display, TEXT("[NZDrive] Batch complete (%d shots)! Exiting cleanly."), BatchShots.Num());
		FGenericPlatformMisc::RequestExit(false);
		return;
	}
	const FNZBatchShot& S = BatchShots[BatchIndex];
	LoadAllRoads(); // for road-name logging of every capture
	BatchFrames = 0;
	BatchSampleFrames = 0;
	BatchSampleSec = 0.0;
	BatchShotTimer = 0.0f;
	bBatchCaptureSent = false;
	BatchPostCaptureFrames = 0;
	bPhotoModeActive = S.bHideHud;
	if (ANZChaosVehiclePawn* MCar = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0))) MCar->bMirrorsEnabled = S.bMirrors;

	if (S.bUseShowcase != bShowcaseQualityActive)
	{
		ApplyQualityPreset(S.bUseShowcase);
	}
	TimeOfDayHours = S.TimeHours;
	UpdateSunForTimeOfDay();

	if (ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
	{
		int32 WantCar = S.CarIdx;
		if (!S.CarId.IsEmpty())
		{
			const int32 ById = FNZCarCatalog::FindIndexById(S.CarId);
			if (ById == INDEX_NONE) UE_LOG(LogTemp, Warning, TEXT("[NZDrive] Batch car id '%s' not in garage"), *S.CarId);
			WantCar = (ById != INDEX_NONE) ? ById : 0;
		}
		if (Car->ActiveCarIndex != WantCar)
		{
			Car->SelectCarByIndex(WantCar);
		}
		bAutopilotActive = false;
		AutopilotLatErrCm = 0.0f;
		if (S.CruiseKph > 1.0f)
		{
			// Motion shot: rolling start LeadM metres before the nominal spot, on the same road, then drive it.
			FVector NomLoc = S.TeleportLoc;
			float NomYaw = S.TeleportYaw;
			if (!S.bHasTeleport && SpawnSpots.IsValidIndex(S.SpawnIdx))
			{
				NomLoc = SpawnSpots[S.SpawnIdx].LocationCm;
				NomYaw = SpawnSpots[S.SpawnIdx].YawDeg;
			}
			float S0 = 0.0f;
			if (BuildDrivePath(NomLoc, NomYaw, S.LeadM * 100.0f + 2000.0f, 90000.0f, S0))
			{
				const float SStart = FMath::Max(0.0f, S0 - S.LeadM * 100.0f);
				FVector Dir;
				const FVector P = DrivePathAt(SStart, &Dir);
				const FVector Left(Dir.Y, -Dir.X, 0.0f);
				const float Yaw = FMath::RadiansToDegrees(FMath::Atan2(Dir.Y, Dir.X));
				Car->TeleportRolling(P + Left * DriveLaneOffCm, Yaw, S.CruiseKph);
				DriveNearIdx = 0;
				DrivePrevYaw = Yaw;
				bAutopilotActive = true;
				UE_LOG(LogTemp, Display, TEXT("[NZDrive] Autopilot path: %d pts, %.0f m, start s=%.0f m, lane offset %.0f cm, road '%s'"),
					DrivePath.Num(), DriveCum.Num() ? DriveCum.Last() * 0.01f : 0.0f, SStart * 0.01f, DriveLaneOffCm, *NearestRoadName(P));
			}
			else
			{
				UE_LOG(LogTemp, Warning, TEXT("[NZDrive] Autopilot: no road near (%.0f, %.0f)"), NomLoc.X, NomLoc.Y);
				Car->TeleportToLocation(NomLoc, NomYaw);
			}
		}
		else if (S.bHasTeleport)
		{
			const float YawRad = FMath::DegreesToRadians(S.TeleportYaw);
			const FVector LeftOffset(FMath::Sin(YawRad) * S.LaneOffsetCm, -FMath::Cos(YawRad) * S.LaneOffsetCm, 0.0f);
			Car->TeleportToLocation(S.TeleportLoc + LeftOffset, S.TeleportYaw);
		}
		else if (S.SpawnIdx >= 0)
		{
			FastTravelToSpot(S.SpawnIdx);
		}
		if (S.bHasFreeCam)
		{
			Car->SetFreeCamera(S.FreeCamLoc, S.FreeCamRot, S.FreeCamFov);
		}
		else
		{
			Car->ClearFreeCamera();
			Car->CameraMode = FMath::Clamp(S.CamMode, 0, 7);
			Car->SnapCameraInstant();
		}
		const bool bNeedHeadlights = (S.TimeHours >= 18.2f || S.TimeHours <= 6.8f);
		if (S.BeamFlip.X >= 0.0f) Car->SetBeamFlip(S.BeamFlip.X, S.BeamFlip.Y);
		Car->SetHeadlights(bNeedHeadlights);
		Car->SetAutomatedControls(0.0f, 0.0f, 0.0f, true);
		ChainPoints = 0.0f;
		ChainMultiplier = 1.0f;
		ChainLabel.Empty();

		RepopulateAITrafficAround(Car->GetActorLocation());
		RefreshDuskStreetlights(Car->GetActorLocation());
	}
}

void ANZHorizonGameMode::FastTravelToSpot(int32 SpotIndex)
{
	if (!SpawnSpots.IsValidIndex(SpotIndex)) return;
	if (ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
	{
		const FNZSpawnSpot& Spot = SpawnSpots[SpotIndex];
		// Authentic New Zealand left-hand traffic lane placement (-165cm left of road centerline!)
		const float YawRad = FMath::DegreesToRadians(Spot.YawDeg);
		const FVector LeftOffset(FMath::Sin(YawRad) * 165.0f, -FMath::Cos(YawRad) * 165.0f, 0.0f);
		Car->TeleportToLocation(Spot.LocationCm + LeftOffset, Spot.YawDeg);
		PushBanner(FString::Printf(TEXT("ARRIVED: %s"), *Spot.Name), Spot.Description);
		bFastTravelOpen = false;
	}
}

// ============================================================================================ capture autopilot
void ANZHorizonGameMode::LoadAllRoads()
{
	if (bAllRoadsLoaded) return;
	bAllRoadsLoaded = true;
	const FString RoadsPath = FPaths::ProjectContentDir() / TEXT("NZData/roads_ue5.json");
	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *RoadsPath)) return;
	TArray<TSharedPtr<FJsonValue>> RootArr;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(JsonText), RootArr)) return;
	for (const auto& Val : RootArr)
	{
		auto Obj = Val->AsObject();
		if (!Obj.IsValid()) continue;
		const TArray<TSharedPtr<FJsonValue>>* PtsJson = nullptr;
		if (!Obj->TryGetArrayField(TEXT("points_cm"), PtsJson) || !PtsJson || PtsJson->Num() < 2) continue;
		FNZRoadPoly R;
		Obj->TryGetStringField(TEXT("name"), R.Name);
		double W = 700.0;
		Obj->TryGetNumberField(TEXT("width_cm"), W);
		R.WidthCm = static_cast<float>(W);
		Obj->TryGetBoolField(TEXT("oneway"), R.bOneway);
		double Lanes = 2.0;
		Obj->TryGetNumberField(TEXT("lanes"), Lanes);
		if (R.bOneway && Lanes < 2.0) R.WidthCm = 0.0f; // single-lane one-way: drive the centre line
		for (const auto& PV : *PtsJson)
		{
			const auto& P = PV->AsArray();
			if (P.Num() >= 3) R.Pts.Add(FVector(P[0]->AsNumber(), P[1]->AsNumber(), P[2]->AsNumber()));
		}
		if (R.Pts.Num() >= 2) AllRoads.Add(MoveTemp(R));
	}
	UE_LOG(LogTemp, Display, TEXT("[NZDrive] Autopilot road network: %d polylines"), AllRoads.Num());
}

FString ANZHorizonGameMode::NearestRoadName(const FVector& Loc, float* OutDistCm) const
{
	float Best = TNumericLimits<float>::Max();
	FString Name = TEXT("(none)");
	for (const FNZRoadPoly& R : AllRoads)
	{
		for (int32 i = 0; i + 1 < R.Pts.Num(); ++i)
		{
			const FVector A(R.Pts[i].X, R.Pts[i].Y, 0.0f), B(R.Pts[i + 1].X, R.Pts[i + 1].Y, 0.0f);
			const float D = FMath::PointDistToSegment(FVector(Loc.X, Loc.Y, 0.0f), A, B);
			if (D < Best)
			{
				Best = D;
				Name = R.Name.IsEmpty() ? TEXT("(unnamed)") : R.Name;
			}
		}
	}
	if (OutDistCm) *OutDistCm = Best;
	return Name;
}

bool ANZHorizonGameMode::BuildDrivePath(const FVector& Loc, float YawDeg, float BackCm, float AheadCm, float& OutS0)
{
	LoadAllRoads();
	DrivePath.Reset();
	DriveCum.Reset();
	const FVector2D L2(Loc.X, Loc.Y);
	const FVector2D YawDir(FMath::Cos(FMath::DegreesToRadians(YawDeg)), FMath::Sin(FMath::DegreesToRadians(YawDeg)));
	int32 BestR = -1, BestSeg = -1;
	float BestScore = 6000.0f, BestT = 0.0f, BestSign = 1.0f;
	for (int32 r = 0; r < AllRoads.Num(); ++r)
	{
		const TArray<FVector>& P = AllRoads[r].Pts;
		for (int32 i = 0; i + 1 < P.Num(); ++i)
		{
			const FVector2D A(P[i].X, P[i].Y), B(P[i + 1].X, P[i + 1].Y);
			const FVector2D AB = B - A;
			const float Len2 = AB.SizeSquared();
			if (Len2 < 1.0f) continue;
			const float T = FMath::Clamp(FVector2D::DotProduct(L2 - A, AB) / Len2, 0.0f, 1.0f);
			const float D = FVector2D::Distance(L2, A + AB * T);
			const float C = FVector2D::DotProduct(AB.GetSafeNormal(), YawDir);
			const float Score = D + 2500.0f * (1.0f - FMath::Abs(C));
			if (Score < BestScore)
			{
				BestScore = Score; BestR = r; BestSeg = i; BestT = T; BestSign = (C >= 0.0f) ? 1.0f : -1.0f;
			}
		}
	}
	if (BestR < 0) return false;
	{
		const FNZRoadPoly& R = AllRoads[BestR];
		DriveLaneOffCm = (R.WidthCm > 0.0f) ? FMath::Clamp(R.WidthCm * 0.25f, 0.0f, 260.0f) : 0.0f;
	}

	// Walk the network from the projection point in one direction, hopping onto connected polylines at their ends.
	auto Walk = [this](int32 RoadIdx, int32 Seg, float T, float Sign, float Length) -> TArray<FVector>
	{
		TArray<FVector> Out;
		const TArray<FVector>* P = &AllRoads[RoadIdx].Pts;
		FVector Prev = FMath::Lerp((*P)[Seg], (*P)[Seg + 1], T);
		int32 Idx = (Sign > 0.0f) ? Seg + 1 : Seg;
		float Acc = 0.0f;
		TSet<int32> Visited;
		Visited.Add(RoadIdx);
		int32 Hops = 0;
		while (Acc < Length && Hops < 40)
		{
			if (Idx >= 0 && Idx < P->Num())
			{
				const FVector Q = (*P)[Idx];
				Acc += FVector::Dist2D(Prev, Q);
				if (FVector::Dist2D(Prev, Q) > 1.0f) Out.Add(Q);
				Prev = Q;
				Idx += (Sign > 0.0f) ? 1 : -1;
				continue;
			}
			// end of this polyline: continue on the best-aligned connected road
			const FVector2D Dir = Out.Num() >= 2 ? FVector2D(Out.Last() - Out[Out.Num() - 2]).GetSafeNormal() : FVector2D(1, 0);
			int32 NextR = -1; int32 NextIdx = 0; float NextSign = 1.0f; float BestDot = 0.35f;
			for (int32 r = 0; r < AllRoads.Num(); ++r)
			{
				if (Visited.Contains(r)) continue;
				const TArray<FVector>& RP = AllRoads[r].Pts;
				const int32 N = RP.Num();
				if (FVector::Dist2D(RP[0], Prev) < 700.0f)
				{
					const float Dt = FVector2D::DotProduct(FVector2D(RP[1] - RP[0]).GetSafeNormal(), Dir);
					if (Dt > BestDot) { BestDot = Dt; NextR = r; NextIdx = 1; NextSign = 1.0f; }
				}
				if (FVector::Dist2D(RP[N - 1], Prev) < 700.0f)
				{
					const float Dt = FVector2D::DotProduct(FVector2D(RP[N - 2] - RP[N - 1]).GetSafeNormal(), Dir);
					if (Dt > BestDot) { BestDot = Dt; NextR = r; NextIdx = N - 2; NextSign = -1.0f; }
				}
			}
			if (NextR < 0) break;
			Visited.Add(NextR);
			P = &AllRoads[NextR].Pts;
			Idx = NextIdx;
			Sign = NextSign;
			++Hops;
		}
		return Out;
	};

	const TArray<FVector>& P0 = AllRoads[BestR].Pts;
	const FVector Proj = FMath::Lerp(P0[BestSeg], P0[BestSeg + 1], BestT);
	TArray<FVector> Back = Walk(BestR, BestSeg, BestT, -BestSign, BackCm);
	TArray<FVector> Ahead = Walk(BestR, BestSeg, BestT, BestSign, AheadCm);
	for (int32 i = Back.Num() - 1; i >= 0; --i) DrivePath.Add(Back[i]);
	const int32 ProjIdx = DrivePath.Num();
	DrivePath.Add(Proj);
	DrivePath.Append(Ahead);
	if (DrivePath.Num() < 3) return false;
	float Cum = 0.0f;
	DriveCum.Add(0.0f);
	for (int32 i = 1; i < DrivePath.Num(); ++i)
	{
		Cum += FVector::Dist2D(DrivePath[i - 1], DrivePath[i]);
		DriveCum.Add(Cum);
	}
	OutS0 = DriveCum[ProjIdx];
	return true;
}

FVector ANZHorizonGameMode::DrivePathAt(float S, FVector* OutDir) const
{
	if (DrivePath.Num() < 2) { if (OutDir) *OutDir = FVector::ForwardVector; return FVector::ZeroVector; }
	S = FMath::Clamp(S, 0.0f, DriveCum.Last());
	int32 Lo = 0, Hi = DriveCum.Num() - 1;
	while (Hi - Lo > 1)
	{
		const int32 Mid = (Lo + Hi) / 2;
		if (DriveCum[Mid] <= S) Lo = Mid; else Hi = Mid;
	}
	const float SegLen = FMath::Max(1.0f, DriveCum[Hi] - DriveCum[Lo]);
	const float A = FMath::Clamp((S - DriveCum[Lo]) / SegLen, 0.0f, 1.0f);
	if (OutDir)
	{
		// smooth the direction over ~6 m so polyline kinks do not jerk the steering
		const FVector D0 = (DrivePath[Hi] - DrivePath[Lo]);
		*OutDir = FVector(D0.X, D0.Y, 0.0f).GetSafeNormal();
	}
	return FMath::Lerp(DrivePath[Lo], DrivePath[Hi], A);
}

float ANZHorizonGameMode::DrivePathProject(const FVector& Loc, float& OutLateralCm)
{
	const int32 N = DrivePath.Num();
	float BestD = TNumericLimits<float>::Max();
	float BestS = 0.0f;
	int32 BestI = DriveNearIdx;
	const int32 I0 = FMath::Max(0, DriveNearIdx - 15), I1 = FMath::Min(N - 2, DriveNearIdx + 80);
	const FVector2D L2(Loc.X, Loc.Y);
	for (int32 i = I0; i <= I1; ++i)
	{
		const FVector2D A(DrivePath[i].X, DrivePath[i].Y), B(DrivePath[i + 1].X, DrivePath[i + 1].Y);
		const FVector2D AB = B - A;
		const float Len2 = FMath::Max(AB.SizeSquared(), 1.0f);
		const float T = FMath::Clamp(FVector2D::DotProduct(L2 - A, AB) / Len2, 0.0f, 1.0f);
		const float D = FVector2D::Distance(L2, A + AB * T);
		if (D < BestD)
		{
			BestD = D; BestI = i; BestS = DriveCum[i] + T * FMath::Sqrt(Len2);
		}
	}
	DriveNearIdx = BestI;
	FVector Dir;
	const FVector P = DrivePathAt(BestS, &Dir);
	const FVector Left(Dir.Y, -Dir.X, 0.0f);
	const FVector RightV(-Dir.Y, Dir.X, 0.0f);
	const FVector LaneC = P + Left * DriveLaneOffCm;
	OutLateralCm = FVector::DotProduct(FVector(Loc.X - LaneC.X, Loc.Y - LaneC.Y, 0.0f), RightV);
	return BestS;
}

float ANZHorizonGameMode::DrivePathMaxCurvature(float S0, float S1) const
{
	float MaxK = 0.0f;
	const float Step = 600.0f;
	FVector DPrev;
	DrivePathAt(S0, &DPrev);
	for (float S = S0 + Step; S <= S1; S += Step)
	{
		FVector D;
		DrivePathAt(S, &D);
		const float Ang = FMath::Acos(FMath::Clamp(FVector::DotProduct(D, DPrev), -1.0f, 1.0f));
		MaxK = FMath::Max(MaxK, Ang / Step);
		DPrev = D;
	}
	return MaxK; // 1/cm
}

void ANZHorizonGameMode::TickAutopilot(ANZChaosVehiclePawn* Car, float DeltaSeconds, float CruiseKph)
{
	if (!Car || DrivePath.Num() < 3) return;
	const FVector Loc = Car->GetActorLocation();
	const float Yaw = Car->GetActorRotation().Yaw;
	const float YawRad = FMath::DegreesToRadians(Yaw);
	const FVector Fwd(FMath::Cos(YawRad), FMath::Sin(YawRad), 0.0f);
	const FVector RightV(-FMath::Sin(YawRad), FMath::Cos(YawRad), 0.0f);
	const float Kph = Car->GetSpeedKph();
	const float Vcm = Kph / 0.036f;

	float Lat = 0.0f;
	const float S = DrivePathProject(Loc, Lat);
	AutopilotLatErrCm = Lat;

	// Pure pursuit on the lane centre line
	const float Look = FMath::Clamp(Vcm * 0.75f, 1000.0f, 3600.0f);
	FVector Dir;
	const FVector Pt = DrivePathAt(S + Look, &Dir);
	const FVector Target = Pt + FVector(Dir.Y, -Dir.X, 0.0f) * DriveLaneOffCm;
	const FVector D = FVector(Target.X - Loc.X, Target.Y - Loc.Y, 0.0f);
	const float Lx = FVector::DotProduct(D, Fwd);
	const float Ly = FVector::DotProduct(D, RightV);
	const float Kappa = 2.0f * Ly / FMath::Max(Lx * Lx + Ly * Ly, 1.0f);         // 1/cm, + = turn right
	const float WB = Car->GetWheelbaseCm();
	float DeltaDeg = FMath::RadiansToDegrees(FMath::Atan(Kappa * WB));

	// Curvature feedback (measured from yaw change per distance travelled, independent of physics time scaling)
	static FVector PrevLoc = FVector::ZeroVector;
	const float Ds = FVector::Dist2D(PrevLoc, Loc);
	if (Ds > 5.0f && Ds < 5000.0f)
	{
		const float KMeas = FMath::DegreesToRadians(FMath::FindDeltaAngleDegrees(DrivePrevYaw, Yaw)) / Ds;
		DeltaDeg += FMath::RadiansToDegrees(FMath::Atan((Kappa - KMeas) * WB)) * 0.6f;
	}
	PrevLoc = Loc;
	DrivePrevYaw = Yaw;

	// Online estimate of front-wheel degrees per unit steering input (speed-sensitive steering curve)
	const float In = Car->GetSmoothedSteerInput();
	if (FMath::Abs(In) > 0.06f)
	{
		const float G = FMath::Abs(Car->GetFrontSteerAngleDeg() / In);
		if (G > 2.0f && G < 60.0f) SteerGainDegPerInput = FMath::Lerp(SteerGainDegPerInput, G, 0.25f);
	}
	const float SteerIn = FMath::Clamp(DeltaDeg / FMath::Max(SteerGainDegPerInput, 4.0f), -1.0f, 1.0f);

	// Speed: cruise, but never faster than the grip allows for the bends ahead (lateral accel limit ~0.85 g)
	const float KAhead = DrivePathMaxCurvature(S, S + FMath::Max(6000.0f, Vcm * 3.0f));
	const float VMaxKph = (KAhead > 1e-7f) ? FMath::Sqrt(830.0f / KAhead) * 0.036f : 999.0f;
	const float TargetKph = FMath::Min(CruiseKph, VMaxKph);
	const float Throttle = FMath::Clamp((TargetKph - Kph) / 12.0f + 0.35f, 0.0f, 1.0f);
	const float Brake = (Kph > TargetKph + 6.0f) ? FMath::Clamp((Kph - TargetKph) / 25.0f, 0.0f, 1.0f) : 0.0f;
	Car->SetAutomatedControls(Brake > 0.0f ? 0.0f : Throttle, Brake, SteerIn, false);

	static int32 LogCounter = 0;
	if ((++LogCounter % 10) == 0)
	{
		UE_LOG(LogTemp, Display, TEXT("[NZDrive] Autopilot s=%.0fm v=%.0f/%.0fkph lat=%.0fcm steer=%.2f gain=%.1f roll=%.1f wheels=%d"),
			S * 0.01f, Kph, TargetKph, Lat, SteerIn, SteerGainDegPerInput, Car->GetActorRotation().Roll, Car->GetWheelsOnGround());
	}
}
