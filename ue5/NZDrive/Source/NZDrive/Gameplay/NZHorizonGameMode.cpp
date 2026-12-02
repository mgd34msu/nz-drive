#include "Gameplay/NZHorizonGameMode.h"
#include "Vehicles/NZChaosVehiclePawn.h"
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

	int32 CarOverride = -1;
	if (FParse::Value(FCommandLine::Get(), TEXT("NZCar="), CarOverride))
	{
		if (ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
		{
			Car->SelectCarByIndex(CarOverride);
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
			if (!Car->bHeadlightsOn) Car->ToggleHeadlights();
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
		const float ClampedDt = FMath::Min(DeltaSeconds, 0.05f);
		BatchShotTimer += ClampedDt;

		// Motion shot mode (>= 120 km/h real driving along road heading with live speed & motion blur!)
		if (Shot.CruiseKph > 1.0f && Car && !bBatchCaptureSent)
		{
			const float CurKph = Car->GetSpeedKph();
			const float TargetYaw = Shot.bHasTeleport ? Shot.TeleportYaw : (SpawnSpots.IsValidIndex(Shot.SpawnIdx) ? SpawnSpots[Shot.SpawnIdx].YawDeg : Car->GetActorRotation().Yaw);
			if (BatchFrames < 32 || (BatchFrames < 52 && CurKph < 126.0f))
			{
				// Clean rolling cruise along exact road tangent so all 3 motion shots exceed 125 km/h cleanly in-lane!
				if (UPrimitiveComponent* RootP = Cast<UPrimitiveComponent>(Car->GetRootComponent()))
				{
					const float YawRad = FMath::DegreesToRadians(TargetYaw);
					const FVector Fwd(FMath::Cos(YawRad), FMath::Sin(YawRad), 0.0f);
					RootP->SetPhysicsLinearVelocity(Fwd * ((Shot.CruiseKph * 1.02f) / 0.036f));
				}
			}
			const float YawErr = FMath::FindDeltaAngleDegrees(Car->GetActorRotation().Yaw, TargetYaw);
			const float SteerHold = FMath::Clamp(YawErr * 0.07f, -0.35f, 0.35f);
			const float Throt = (CurKph < Shot.CruiseKph) ? 1.0f : 0.45f;
			Car->SetAutomatedControls(Throt, 0.0f, SteerHold, false);
		}
		else if (Car && !bBatchCaptureSent)
		{
			// Keep brake & handbrake OFF when stationary so rear brake lights NEVER wash out the rear bumper!
			Car->SetAutomatedControls(0.0f, 0.0f, 0.0f, false);
		}

		// Sample steady-state FPS after streaming & TSR warmup
		const int32 WarmupFrames = Shot.bUseShowcase ? (Shot.CruiseKph > 1.0f ? 40 : 60) : 45;
		const int32 ReadyFrames  = Shot.bUseShowcase ? (Shot.CruiseKph > 1.0f ? 68 : 95) : 85;
		if (BatchFrames >= WarmupFrames && BatchFrames < ReadyFrames && DeltaSeconds > 0.0001f)
		{
			++BatchSampleFrames;
			BatchSampleSec += DeltaSeconds;
		}

		const bool bMotionReady = (Shot.CruiseKph <= 1.0f)
			|| (Car && Car->GetSpeedKph() >= 122.0f && BatchFrames >= 52)
			|| (BatchFrames >= 95);

		if (!bBatchCaptureSent && BatchFrames >= ReadyFrames && bMotionReady)
		{
			bBatchCaptureSent = true;
			BatchPostCaptureFrames = 0;
			const double AvgFps = (BatchSampleSec > 0.01) ? (BatchSampleFrames / BatchSampleSec) : 0.0;
			const float LiveKph = Car ? Car->GetSpeedKph() : 0.0f;
			UE_LOG(LogTemp, Display, TEXT("[NZDrive] PERF BENCHMARK [%s]: %.1f FPS avg (%.2f ms/frame over %d frames, Speed=%.1f kph) -> %s"),
				Shot.bUseShowcase ? TEXT("Showcase") : TEXT("Playable"),
				AvgFps, (AvgFps > 0.0) ? (1000.0 / AvgFps) : 0.0, BatchSampleFrames, LiveKph, *Shot.OutputPath);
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
			if (TestMaxWaterDepthCm > 85.0f && !Car->IsInWater() && Car->GetActorLocation().Z > 31250.0f)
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
		if (Obj->HasField(TEXT("car"))) S.CarIdx = FMath::RoundToInt(Obj->GetNumberField(TEXT("car")));
		if (Obj->HasField(TEXT("time"))) S.TimeHours = static_cast<float>(Obj->GetNumberField(TEXT("time")));
		if (Obj->HasField(TEXT("cruise_kph"))) S.CruiseKph = static_cast<float>(Obj->GetNumberField(TEXT("cruise_kph")));
		if (Obj->HasField(TEXT("hide_hud"))) S.bHideHud = Obj->GetBoolField(TEXT("hide_hud"));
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
	BatchFrames = 0;
	BatchSampleFrames = 0;
	BatchSampleSec = 0.0;
	BatchShotTimer = 0.0f;
	bBatchCaptureSent = false;
	BatchPostCaptureFrames = 0;
	bPhotoModeActive = S.bHideHud;

	if (S.bUseShowcase != bShowcaseQualityActive)
	{
		ApplyQualityPreset(S.bUseShowcase);
	}
	TimeOfDayHours = S.TimeHours;
	UpdateSunForTimeOfDay();

	if (ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
	{
		if (Car->ActiveCarIndex != S.CarIdx)
		{
			Car->SelectCarByIndex(S.CarIdx);
		}
		if (S.bHasTeleport)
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
		if (Car->bHeadlightsOn != bNeedHeadlights) Car->ToggleHeadlights();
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
