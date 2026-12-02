#include "Gameplay/NZHorizonGameMode.h"
#include "Vehicles/NZChaosVehiclePawn.h"
#include "UI/NZHorizonHUD.h"
#include "Engine/DirectionalLight.h"
#include "Engine/SkyLight.h"
#include "Components/SkyLightComponent.h"
#include "Engine/StaticMeshActor.h"
#include "Components/StaticMeshComponent.h"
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
	LoadManifestFromDisk();
	float TimeOverride = -1.0f;
	if (FParse::Value(FCommandLine::Get(), TEXT("NZTime="), TimeOverride))
	{
		TimeOfDayHours = FMath::Clamp(TimeOverride, 5.5f, 22.5f);
	}
	UpdateSunForTimeOfDay();
	// One-shot SkyLight recapture at startup -> instant crisp sky bounce & reflections at 0.0ms/frame steady-state cost!
	for (TActorIterator<ASkyLight> SkyIt(GetWorld()); SkyIt; ++SkyIt)
	{
		if (USkyLightComponent* SLC = SkyIt->GetLightComponent())
		{
			SLC->RecaptureSky();
		}
	}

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
		}
	}
	// Turn on headlights automatically at dusk/night!
	if (TimeOfDayHours >= 18.2f || TimeOfDayHours <= 6.8f)
	{
		if (ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
		{
			if (!Car->bHeadlightsOn) Car->ToggleHeadlights();
		}
	}
	if (AutoCapturePath.IsEmpty())
	{
		PushBanner(
			TEXT("QUEENSTOWN  |  SOUTHERN ALPS, NEW ZEALAND"),
			TEXT("G: GARAGE   [ / ]: SWAP CAR   C: PAINT   V: CAMERA   T: TIME OF DAY")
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

	// Optional automated screenshot after full streaming & TSR convergence (-NZScreenshot=/path.png) + real FPS telemetry!
	if (!AutoCapturePath.IsEmpty())
	{
		static int32 TotalFrames = 0;
		static int32 SampleFrames = 0;
		static double SampleTimeSec = 0.0;
		++TotalFrames;
		const float ClampedDt = FMath::Min(DeltaSeconds, 0.05f);
		// Wait past initial cold shader/streaming warmup (frames 1..44), then measure steady-state FPS over frames 45..85!
		if (TotalFrames >= 45 && TotalFrames < 85 && DeltaSeconds > 0.0001f)
		{
			++SampleFrames;
			SampleTimeSec += DeltaSeconds;
		}
		AutoCaptureTimer += ClampedDt;
		if (!bCaptureRequested && TotalFrames >= 85 && AutoCaptureTimer >= 3.4f)
		{
			bCaptureRequested = true;
			const double AvgFps = (SampleTimeSec > 0.01) ? (SampleFrames / SampleTimeSec) : 0.0;
			UE_LOG(LogTemp, Display, TEXT("[NZDrive] PERF BENCHMARK: %.1f FPS avg (%.2f ms/frame over %d frames) -> %s"),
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
	UGameplayStatics::SetGamePaused(this, bPhotoModeActive);
}

void ANZHorizonGameMode::CycleTimeOfDayPreset()
{
	static const float Presets[] = { 7.0f, 11.5f, 16.5f, 18.8f, 22.0f };
	float Next = Presets[0];
	for (float H : Presets)
	{
		if (H > TimeOfDayHours + 0.5f)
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
	// Southern Hemisphere solar arc (Queenstown lat -45.03°): sun travels across the NORTHERN sky (-Y in UE5)!
	const float Angle = ((TimeOfDayHours - 6.0f) / 12.0f) * PI;
	const float PitchDeg = -FMath::RadiansToDegrees(FMath::Asin(FMath::Clamp(FMath::Sin(Angle) * 0.78f, -0.95f, 0.95f)));
	const float YawDeg = -90.0f + FMath::Cos(Angle) * 75.0f;

	TActorIterator<ADirectionalLight> It(GetWorld());
	if (It)
	{
		It->SetActorRotation(FRotator(PitchDeg, YawDeg, 0.0f));
	}
	for (TActorIterator<ASkyLight> SkyIt(GetWorld()); SkyIt; ++SkyIt)
	{
		if (USkyLightComponent* SLC = SkyIt->GetLightComponent())
		{
			SLC->RecaptureSky();
		}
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
