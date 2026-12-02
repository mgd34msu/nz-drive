#include "Vehicles/NZChaosVehiclePawn.h"
#include "Vehicles/NZVehicleWheels.h"
#include "Vehicles/NZVehicleAudioComponent.h"
#include "Gameplay/NZHorizonGameMode.h"
#include "ChaosWheeledVehicleMovementComponent.h"
#include "Camera/CameraComponent.h"
#include "GameFramework/SpringArmComponent.h"
#include "Components/SpotLightComponent.h"
#include "Components/PointLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Engine/StaticMesh.h"
#include "Engine/SkeletalMesh.h"
#include "UObject/ConstructorHelpers.h"
#include "Kismet/GameplayStatics.h"

ANZChaosVehiclePawn::ANZChaosVehiclePawn()
{
	PrimaryActorTick.bCanEverTick = true;

	// Attach Epic's rigged Chaos SportsCar SkeletalMesh + AnimBP for real 4-wheel Chaos physics, steering & suspension!
	if (USkeletalMeshComponent* SkelMesh = GetMesh())
	{
		static ConstructorHelpers::FObjectFinder<USkeletalMesh> SportsMesh(TEXT("/Game/Vehicles/SportsCar/SKM_SportsCar.SKM_SportsCar"));
		if (SportsMesh.Succeeded())
		{
			SkelMesh->SetSkeletalMesh(SportsMesh.Object);
		}
		static ConstructorHelpers::FClassFinder<UAnimInstance> SportsAnim(TEXT("/Game/Vehicles/SportsCar/ABP_SportsCar"));
		if (SportsAnim.Succeeded())
		{
			SkelMesh->SetAnimInstanceClass(SportsAnim.Class);
		}
		SkelMesh->SetSimulatePhysics(true);
		SkelMesh->SetCollisionProfileName(TEXT("Vehicle"));
		SkelMesh->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
		// SKM_SportsCar is the bone/physics rig; hide its dummy skeleton geometry while keeping attached AAA meshes visible
		SkelMesh->SetRenderInMainPass(false);
		SkelMesh->SetCastShadow(false);
	}

	// Load Ferrari 458 Spider meshes dynamically in BeginPlay() so CDO never roots them during Python asset re-imports!
	static ConstructorHelpers::FObjectFinder<UStaticMesh> FallbackBodyMesh(TEXT("/Game/Vehicles/SportsCar/SM_SportsCar.SM_SportsCar"));
	static ConstructorHelpers::FObjectFinder<UStaticMesh> FallbackWheelMesh(TEXT("/Game/Vehicles/SportsCar/SM_SportsCar_Wheel.SM_SportsCar_Wheel"));

	BodyVisualMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("BodyVisualMesh"));
	BodyVisualMesh->SetupAttachment(GetMesh(), FName("Root"));
	BodyVisualMesh->SetRelativeLocation(FVector(0.0f, 0.0f, -13.5f)); // Planted low-slung Ferrari 458 factory stance — tight wheel-arch fitment!
	BodyVisualMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	BodyVisualMesh->SetCastShadow(true);
	if (FallbackBodyMesh.Succeeded())
	{
		BodyVisualMesh->SetStaticMesh(FallbackBodyMesh.Object);
	}

	DriverVisualMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("DriverVisualMesh"));
	DriverVisualMesh->SetupAttachment(BodyVisualMesh);
	DriverVisualMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	DriverVisualMesh->SetCastShadow(true);

	GlassVisualMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("GlassVisualMesh"));
	GlassVisualMesh->SetupAttachment(BodyVisualMesh);
	GlassVisualMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	GlassVisualMesh->SetCastShadow(false);
	GlassVisualMesh->SetVisibility(false);

	// Exact 2011 Ferrari 458 Spider wheel hub positions in clean upright car-space (outer rim face = +Y)
	// Exact CAD hub coordinates matching SM_Ferrari458_Body's wheelbase-centered origin (+17.05cm forward shift!)
	WheelBaseLocations[0] = FVector( 132.5f, -84.2f, 45.8f); // FL
	WheelBaseLocations[1] = FVector( 132.5f,  82.9f, 46.0f); // FR
	WheelBaseLocations[2] = FVector(-132.5f, -82.1f, 45.8f); // BL
	WheelBaseLocations[3] = FVector(-132.5f,  82.4f, 45.8f); // BR

	auto MakeWheelVis = [&](const TCHAR* CompName, int32 Idx, bool bLeftSide) -> UStaticMeshComponent*
	{
		UStaticMeshComponent* W = CreateDefaultSubobject<UStaticMeshComponent>(CompName);
		W->SetupAttachment(BodyVisualMesh);
		W->SetRelativeLocation(WheelBaseLocations[Idx]);
		W->SetRelativeRotation(bLeftSide ? FRotator(0.0f, 180.0f, 0.0f) : FRotator::ZeroRotator);
		W->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		W->SetCastShadow(true);
		if (FallbackWheelMesh.Succeeded())
		{
			W->SetStaticMesh(FallbackWheelMesh.Object);
		}
		return W;
	};
	WheelMeshFL = MakeWheelVis(TEXT("WheelMeshFL"), 0, true);
	WheelMeshFR = MakeWheelVis(TEXT("WheelMeshFR"), 1, false);
	WheelMeshBL = MakeWheelVis(TEXT("WheelMeshBL"), 2, true);
	WheelMeshBR = MakeWheelVis(TEXT("WheelMeshBR"), 3, false);

	// Forza Horizon low & wide automotive chase framing (full car + tires + diffuser + towering mountains!)
	SpringArm = CreateDefaultSubobject<USpringArmComponent>(TEXT("SpringArm"));
	SpringArm->SetupAttachment(GetRootComponent());
	SpringArm->TargetArmLength = 540.0f;
	SpringArm->SetRelativeLocation(FVector(0.0f, 0.0f, 118.0f));
	SpringArm->SetRelativeRotation(FRotator(-6.2f, 0.0f, 0.0f));
	SpringArm->bEnableCameraLag = true;
	SpringArm->CameraLagSpeed = 12.0f;
	SpringArm->bEnableCameraRotationLag = true;
	SpringArm->CameraRotationLagSpeed = 9.0f;
	SpringArm->bInheritPitch = false;
	SpringArm->bInheritRoll = false;
	SpringArm->bDoCollisionTest = false;

	ChaseCamera = CreateDefaultSubobject<UCameraComponent>(TEXT("ChaseCamera"));
	ChaseCamera->SetupAttachment(SpringArm, USpringArmComponent::SocketName);
	ChaseCamera->SetFieldOfView(78.0f);

	// Working dual LED SpotLight headlights for Southern Alps dusk/night drives!
	auto SetupHeadlight = [this](const TCHAR* Name, float SideY)
	{
		USpotLightComponent* Light = CreateDefaultSubobject<USpotLightComponent>(Name);
		Light->SetupAttachment(GetRootComponent());
		Light->SetRelativeLocation(FVector(210.0f, SideY, 72.0f));
		Light->SetRelativeRotation(FRotator(-4.5f, 0.0f, 0.0f));
		Light->SetIntensity(0.0f);
		Light->SetAttenuationRadius(16000.0f);
		Light->SetOuterConeAngle(36.0f);
		Light->SetInnerConeAngle(16.0f);
		Light->SetLightColor(FLinearColor(1.0f, 0.96f, 0.88f));
		return Light;
	};
	LeftHeadlight = SetupHeadlight(TEXT("LeftHeadlight"), -72.0f);
	RightHeadlight = SetupHeadlight(TEXT("RightHeadlight"), 72.0f);

	// Dynamic Ferrari Brake Lights (OFF when parked/cruising so ZERO orange spots bleed onto painted bumper; glow ONLY when braking!)
	auto SetupBrakeLight = [this](const TCHAR* Name, float SideY)
	{
		UPointLightComponent* BL = CreateDefaultSubobject<UPointLightComponent>(Name);
		BL->SetupAttachment(BodyVisualMesh);
		BL->SetRelativeLocation(FVector(-232.0f, SideY, 74.0f));
		BL->SetIntensity(0.0f);
		BL->SetAttenuationRadius(135.0f);
		BL->SetSourceRadius(6.0f);
		BL->SetLightColor(FLinearColor(1.0f, 0.04f, 0.02f));
		BL->SetCastShadows(false);
		return BL;
	};
	LeftBrakeLight = SetupBrakeLight(TEXT("LeftBrakeLight"), -64.0f);
	RightBrakeLight = SetupBrakeLight(TEXT("RightBrakeLight"), 64.0f);

	// Procedural Ferrari Exhaust + Wind + Tire Screech + Lake Water Synth Audio
	EngineAudio = CreateDefaultSubobject<UNZVehicleAudioComponent>(TEXT("EngineAudio"));
	EngineAudio->SetupAttachment(GetRootComponent());

	// Configure complete Chaos Wheeled Vehicle 4-wheel suspension, torque curve, transmission & Ackermann steering!
	if (UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		Move->bReverseAsBrake = true;
		Move->DragCoefficient = 0.29f;
		Move->DownforceCoefficient = 0.55f;
		Move->ChassisWidth = 192.0f;
		Move->ChassisHeight = 136.0f;
		Move->bLegacyWheelFrictionPosition = false; // Apply cornering forces at ground contact patch (eliminates roll wobble!)

		Move->WheelSetups.SetNum(4);
		Move->WheelSetups[0].WheelClass = UNZWheelFront::StaticClass();
		Move->WheelSetups[0].BoneName = FName("Phys_Wheel_FL");
		Move->WheelSetups[1].WheelClass = UNZWheelFront::StaticClass();
		Move->WheelSetups[1].BoneName = FName("Phys_Wheel_FR");
		Move->WheelSetups[2].WheelClass = UNZWheelRear::StaticClass();
		Move->WheelSetups[2].BoneName = FName("Phys_Wheel_BL");
		Move->WheelSetups[3].WheelClass = UNZWheelRear::StaticClass();
		Move->WheelSetups[3].BoneName = FName("Phys_Wheel_BR");

		Move->EngineSetup.MaxTorque = 1120.0f;
		Move->EngineSetup.MaxRPM = 8500.0f;
		Move->EngineSetup.EngineIdleRPM = 1100.0f;
		Move->EngineSetup.EngineBrakeEffect = 0.24f;
		Move->EngineSetup.EngineRevUpMOI = 0.85f; // Instant razor-sharp Ferrari throttle response!
		Move->EngineSetup.EngineRevDownRate = 1200.0f;
		FRichCurve* Curve = Move->EngineSetup.TorqueCurve.GetRichCurve();
		Curve->Reset();
		Curve->AddKey(900.0f, 820.0f);
		Curve->AddKey(2400.0f, 1040.0f);
		Curve->AddKey(5400.0f, 1120.0f);
		Curve->AddKey(7600.0f, 1060.0f);
		Curve->AddKey(8500.0f, 920.0f);

		Move->TransmissionSetup.bUseAutomaticGears = true;
		Move->TransmissionSetup.bUseAutoReverse = true;
		Move->TransmissionSetup.FinalRatio = 3.25f;
		Move->TransmissionSetup.ChangeUpRPM = 7400.0f;
		Move->TransmissionSetup.ChangeDownRPM = 3400.0f;
		Move->TransmissionSetup.GearChangeTime = 0.06f; // Lightning 60ms dual-clutch F1 shifts!
		Move->TransmissionSetup.ForwardGearRatios = { 3.15f, 2.22f, 1.65f, 1.28f, 1.02f, 0.82f };
		Move->TransmissionSetup.ReverseGearRatios = { 3.40f };

		// Single clean Forza speed-sensitive steering curve (NO duplicate OnSteer taper!)
		Move->SteeringSetup.SteeringType = ESteeringType::Ackermann;
		Move->SteeringSetup.AngleRatio = 0.76f;
		FRichCurve* SteerCurve = Move->SteeringSetup.SteeringCurve.GetRichCurve();
		SteerCurve->Reset();
		SteerCurve->AddKey(0.0f, 1.00f);
		SteerCurve->AddKey(60.0f, 0.78f);
		SteerCurve->AddKey(140.0f, 0.54f);
		SteerCurve->AddKey(240.0f, 0.36f);
		SteerCurve->AddKey(340.0f, 0.26f);
	}
}

void ANZChaosVehiclePawn::BeginPlay()
{
	Super::BeginPlay();
	// Dynamically load the 287K-tri 2011 Ferrari 458 Spider Body & Wheels at runtime (keeps editor Python re-imports 100% unrooted!)
	if (UStaticMesh* FBody = LoadObject<UStaticMesh>(nullptr, TEXT("/Game/Vehicles/Ferrari458/SM_Ferrari458_Body.SM_Ferrari458_Body")))
	{
		if (BodyVisualMesh) BodyVisualMesh->SetStaticMesh(FBody);
	}
	if (UStaticMesh* FDriver = LoadObject<UStaticMesh>(nullptr, TEXT("/Game/Vehicles/Ferrari458/SM_NZ_Driver.SM_NZ_Driver")))
	{
		if (DriverVisualMesh) DriverVisualMesh->SetStaticMesh(FDriver);
	}
	if (UStaticMesh* FWheel = LoadObject<UStaticMesh>(nullptr, TEXT("/Game/Vehicles/Ferrari458/SM_Ferrari458_Wheel.SM_Ferrari458_Wheel")))
	{
		if (WheelMeshFL) WheelMeshFL->SetStaticMesh(FWheel);
		if (WheelMeshFR) WheelMeshFR->SetStaticMesh(FWheel);
		if (WheelMeshBL) WheelMeshBL->SetStaticMesh(FWheel);
		if (WheelMeshBR) WheelMeshBR->SetStaticMesh(FWheel);
	}
	// Only override wheel hub offsets from SKM_SportsCar bones when falling back to SM_SportsCar (Ferrari 458 has exact 1:1 hub coords!)
	if (BodyVisualMesh && BodyVisualMesh->GetStaticMesh() && BodyVisualMesh->GetStaticMesh()->GetName().Contains(TEXT("SportsCar")))
	{
		if (USkeletalMeshComponent* Skel = GetMesh())
		{
			static const FName WheelBones[4] = { FName("Phys_Wheel_FL"), FName("Phys_Wheel_FR"), FName("Phys_Wheel_BL"), FName("Phys_Wheel_BR") };
			UStaticMeshComponent* WheelComps[4] = { WheelMeshFL, WheelMeshFR, WheelMeshBL, WheelMeshBR };
			for (int32 i = 0; i < 4; ++i)
			{
				const int32 BoneIdx = Skel->GetBoneIndex(WheelBones[i]);
				if (BoneIdx != INDEX_NONE && WheelComps[i])
				{
					const FVector RefLoc = Skel->GetBoneLocation(WheelBones[i], EBoneSpaces::ComponentSpace);
					if (!RefLoc.IsNearlyZero())
					{
						const float SideSign = (RefLoc.Y >= 0.0f) ? 1.0f : -1.0f;
						WheelBaseLocations[i] = FVector(RefLoc.X, RefLoc.Y - SideSign * 9.5f, RefLoc.Z);
						WheelComps[i]->SetRelativeLocation(WheelBaseLocations[i]);
					}
				}
			}
		}
	}

	// Snap cleanly onto the exact road/landscape surface at spawn!
	FHitResult Hit;
	FCollisionQueryParams Params;
	Params.AddIgnoredActor(this);
	const FVector Cur = GetActorLocation();
	if (GetWorld()->LineTraceSingleByChannel(Hit, FVector(Cur.X, Cur.Y, Cur.Z + 8000.0f), FVector(Cur.X, Cur.Y, Cur.Z - 20000.0f), ECC_WorldStatic, Params))
	{
		SetActorLocation(Hit.ImpactPoint + FVector(0.0f, 0.0f, 12.0f), false, nullptr, ETeleportType::TeleportPhysics);
	}
	LastSafeLocation = GetActorLocation();
	LastSafeRotation = GetActorRotation();
	UE_LOG(LogTemp, Log, TEXT("[NZChaosVehiclePawn] Spawned at (%.1f, %.1f, %.1f) Yaw=%.1f"),
		LastSafeLocation.X, LastSafeLocation.Y, LastSafeLocation.Z, LastSafeRotation.Yaw);
	SelectCarByIndex(ActiveCarIndex);
}

void ANZChaosVehiclePawn::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	const FVector Loc = GetActorLocation();
	const FVector Vel = GetVelocity();
	const FVector Fwd = GetActorForwardVector();
	const FVector Right = GetActorRightVector();
	const float VFwd = FVector::DotProduct(Vel, Fwd);
	const float VLat = FVector::DotProduct(Vel, Right);
	const float HorizSpeed = FMath::Sqrt(VFwd * VFwd + VLat * VLat);
	const float SpeedKph = HorizSpeed * 0.036f;

	if (HorizSpeed > 250.0f) // > 9 kph
	{
		SlipAngleDeg = FMath::Abs(FMath::RadiansToDegrees(FMath::Atan2(VLat, FMath::Max(FMath::Abs(VFwd), 200.0f))));
	}
	else
	{
		SlipAngleDeg = 0.0f;
	}

	// 1. Real Archimedes Buoyancy + Quadratic Hydrodynamic Water Drag + Wave Bobbing Physics (Lake Wakatipu & Lake Hayes!)
	float WaterSurfaceZ = -1e9f;
	const bool bInLakeHayes = (FMath::Abs(Loc.X - 305000.0f) < 120000.0f && FMath::Abs(Loc.Y - (-110000.0f)) < 190000.0f);
	if (bInLakeHayes && Loc.Z < 33080.0f)
	{
		WaterSurfaceZ = 33000.0f;
	}
	else if (Loc.Z < 31130.0f)
	{
		WaterSurfaceZ = 31050.0f;
	}

	const float CarBottomZ = Loc.Z - 28.0f;
	const float SubmergedCm = (WaterSurfaceZ > -1e8f) ? (WaterSurfaceZ - CarBottomZ) : 0.0f;
	WaterDepthCm = FMath::Max(0.0f, SubmergedCm);
	bInWater = (SubmergedCm > 4.0f);

	UPrimitiveComponent* RootPrim = Cast<UPrimitiveComponent>(GetRootComponent());
	if (bInWater && RootPrim && RootPrim->IsSimulatingPhysics())
	{
		const float SubFrac = FMath::Clamp(SubmergedCm / 135.0f, 0.0f, 1.25f);
		const float MassKg = FMath::Max(RootPrim->GetMass(), 1000.0f);
		const float TimeSec = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0f;
		// Gentle wave bobbing + Archimedes upward buoyancy force + vertical hydrodynamic heave damping (smooth realistic floating, zero pogo!)
		const float WaveOsc = FMath::Sin(TimeSec * 2.2f + Loc.X * 0.0045f + Loc.Y * 0.003f) * 0.045f;
		const float BuoyForceZ = MassKg * 980.0f * FMath::Clamp(SubFrac * 1.05f + WaveOsc, 0.0f, 1.22f);
		const float HeaveDampZ = -Vel.Z * MassKg * (4.8f * FMath::Clamp(SubFrac, 0.25f, 1.0f));
		RootPrim->AddForce(FVector(0.0f, 0.0f, BuoyForceZ + HeaveDampZ));

		// Quadratic hydrodynamic drag (proper metric units: SpeedMs in m/s -> smooth realistic splash resistance!)
		const float SpeedMag = Vel.Size();
		if (SpeedMag > 1.0f)
		{
			const float SpeedMs = SpeedMag * 0.01f;
			const float DragAccelCms2 = (0.40f * SpeedMs + 0.065f * SpeedMs * SpeedMs) * 100.0f;
			const FVector DragForce = -Vel.GetSafeNormal() * (MassKg * DragAccelCms2 * FMath::Clamp(SubFrac, 0.20f, 1.0f));
			RootPrim->AddForce(DragForce);
		}

		// Local-space hydrostatic righting torque + angular water damping so car floats upright on waves!
		const FVector UpVec = GetActorUpVector();
		const FVector RightingAxis = FVector::CrossProduct(UpVec, FVector::UpVector);
		const FVector AngVel = RootPrim->GetPhysicsAngularVelocityInRadians();
		RootPrim->SetPhysicsAngularVelocityInRadians(AngVel * FMath::Exp(-5.5f * DeltaSeconds));
		RootPrim->AddTorqueInRadians(RightingAxis * (MassKg * 260000.0f));

		if (SubmergedCm > 95.0f && !bAutomatedInputActive)
		{
			WaterSubmergedSeconds += DeltaSeconds;
			if (WaterSubmergedSeconds > 3.5f)
			{
				WaterSubmergedSeconds = 0.0f;
				if (ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this)))
				{
					GM->PushBanner(TEXT("WATER HAZARD"), TEXT("RECOVERING VEHICLE TO NEAREST ROAD"));
				}
				ResetToRoad();
			}
		}
		else
		{
			WaterSubmergedSeconds = FMath::Max(0.0f, WaterSubmergedSeconds - DeltaSeconds);
		}
	}
	else
	{
		WaterSubmergedSeconds = 0.0f;
	}

	// 2. Ground / airtime detection via short vertical trace (only record LastSafeLocation when dry on land!)
	FHitResult Hit;
	const FVector Start = Loc + FVector(0, 0, 50.0f);
	const FVector End = Start - FVector(0, 0, 140.0f);
	FCollisionQueryParams Params;
	Params.AddIgnoredActor(this);
	const bool bGrounded = GetWorld()->LineTraceSingleByChannel(Hit, Start, End, ECC_Visibility, Params);
	if (bGrounded)
	{
		AirborneSeconds = 0.0f;
		if (!bInWater && Loc.Z > 31250.0f)
		{
			LastSafeLocation = Loc;
			LastSafeRotation = FRotator(0.0f, GetActorRotation().Yaw, 0.0f);
		}
	}
	else
	{
		AirborneSeconds += DeltaSeconds;
	}

	// 3. Smooth Forza-Grade Progressive Steering + Yaw Stability Assist + High-Speed Aero Downforce!
	if (UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		// Progressive steering smoothing: snappy return-to-center (9.0/s), smooth keyboard turn-in (4.8/s -> 3.4/s at speed)
		const float TurnInRate = FMath::Lerp(5.4f, 3.2f, FMath::Clamp(SpeedKph / 240.0f, 0.0f, 1.0f));
		const bool bReturning = (FMath::Abs(RawSteerInput) < 0.05f) || (RawSteerInput * SmoothedSteerInput < 0.0f);
		const float SteerRate = bReturning ? 9.5f : TurnInRate;
		SmoothedSteerInput = FMath::FInterpConstantTo(SmoothedSteerInput, RawSteerInput, DeltaSeconds, SteerRate);
		Move->SetSteeringInput(SmoothedSteerInput);

		// Hydrolock / water traction loss when submerged past 75cm
		Move->SetThrottleInput((bInWater && SubmergedCm > 75.0f) ? 0.0f : RawThrottleInput);

		// Forza Normal-Steering Stability Assist & Aero Downforce when grounded & not handbrake-drifting!
		if (bGrounded && !bInWater && RootPrim && RootPrim->IsSimulatingPhysics())
		{
			const float MassKg = FMath::Max(RootPrim->GetMass(), 1000.0f);
			// Speed-squared supercar aero downforce keeps all 4 tires glued at 160-340 kph!
			const float SpeedMs = HorizSpeed * 0.01f;
			RootPrim->AddForce(FVector(0.0f, 0.0f, -MassKg * 0.16f * SpeedMs * SpeedMs));

			// Progressive yaw stability & lateral grip assist (eliminates twitchy keyboard snap-spins!)
			if (!bHandbrakeHeld && bTCSEnabled && HorizSpeed > 550.0f)
			{
				const FVector AngVel = RootPrim->GetPhysicsAngularVelocityInRadians();
				// Gently damp excessive yaw spin rate and lateral slide velocity
				const float SlipRatio = FMath::Clamp((SlipAngleDeg - 8.0f) / 22.0f, 0.0f, 1.0f);
				if (SlipRatio > 0.0f)
				{
					// Counter-lateral stabilizing force (keeps apex line crisp without feeling artificial)
					const FVector LatFix = -Right * VLat * MassKg * (1.8f * SlipRatio);
					RootPrim->AddForce(LatFix);
				}
				// Smooth yaw angular velocity damping proportional to speed
				const float YawDamp = FMath::Clamp(1.0f - (2.4f + 3.2f * SlipRatio) * DeltaSeconds, 0.72f, 1.0f);
				RootPrim->SetPhysicsAngularVelocityInRadians(FVector(AngVel.X * 0.96f, AngVel.Y * 0.96f, AngVel.Z * YawDamp));
			}
		}

		// Animate all 4 upright alloy wheels (real Chaos steering, rolling spin & suspension travel!)
		UStaticMeshComponent* WheelComps[4] = { WheelMeshFL, WheelMeshFR, WheelMeshBL, WheelMeshBR };
		const float RollDeltaDeg = (VFwd / 35.5f) * (180.0f / PI) * DeltaSeconds;
		for (int32 i = 0; i < 4 && i < Move->Wheels.Num(); ++i)
		{
			if (!WheelComps[i] || !Move->Wheels[i]) continue;
			const bool bLeft = (i == 0 || i == 2);
			WheelSpinDeg[i] = FMath::Fmod(WheelSpinDeg[i] + (bLeft ? RollDeltaDeg : -RollDeltaDeg), 360.0f);
			const float SteerDeg = (i < 2) ? Move->Wheels[i]->GetSteerAngle() : 0.0f;
			const float SuspZ = FMath::Clamp(Move->Wheels[i]->GetSuspensionOffset(), -6.0f, 6.0f);
			WheelComps[i]->SetRelativeLocation(WheelBaseLocations[i] + FVector(0.0f, 0.0f, SuspZ));
			WheelComps[i]->SetRelativeRotation(FRotator(WheelSpinDeg[i], (bLeft ? 180.0f : 0.0f) + SteerDeg, 0.0f));
		}
	}

	if (EngineAudio)
	{
		const bool bHydro = (bInWater && WaterDepthCm > 75.0f);
		EngineAudio->UpdateTelemetry(GetEngineRPM(), RawThrottleInput, SpeedKph, SlipAngleDeg, WaterDepthCm, bHydro);
	}

	// Dynamic LED brake light intensity: OFF when cruising/parked (ZERO orange bumper reflections!), blazing scarlet ONLY when braking!
	const float BrakeGlow = (RawBrakeInput > 0.05f || bHandbrakeHeld) ? 4200.0f : 0.0f;
	if (LeftBrakeLight) LeftBrakeLight->SetIntensity(BrakeGlow);
	if (RightBrakeLight) RightBrakeLight->SetIntensity(BrakeGlow);

	UpdateCameraForMode(DeltaSeconds);
}

void ANZChaosVehiclePawn::SetAutomatedControls(float Throttle, float Brake, float Steer, bool bHandbrake)
{
	bAutomatedInputActive = true;
	RawThrottleInput = FMath::Clamp(Throttle, 0.0f, 1.0f);
	RawBrakeInput = FMath::Clamp(Brake, 0.0f, 1.0f);
	RawSteerInput = FMath::Clamp(Steer, -1.0f, 1.0f);
	bHandbrakeHeld = bHandbrake;
	if (UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		Move->SetBrakeInput(RawBrakeInput);
		Move->SetHandbrakeInput(bHandbrake);
	}
}

void ANZChaosVehiclePawn::SetupPlayerInputComponent(UInputComponent* PlayerInputComponent)
{
	Super::SetupPlayerInputComponent(PlayerInputComponent);
	PlayerInputComponent->BindAxis(TEXT("Throttle"), this, &ANZChaosVehiclePawn::OnThrottle);
	PlayerInputComponent->BindAxis(TEXT("Brake"), this, &ANZChaosVehiclePawn::OnBrake);
	PlayerInputComponent->BindAxis(TEXT("Steer"), this, &ANZChaosVehiclePawn::OnSteer);

	PlayerInputComponent->BindAction(TEXT("Handbrake"), IE_Pressed, this, &ANZChaosVehiclePawn::OnHandbrakePressed);
	PlayerInputComponent->BindAction(TEXT("Handbrake"), IE_Released, this, &ANZChaosVehiclePawn::OnHandbrakeReleased);
	PlayerInputComponent->BindAction(TEXT("NextCar"), IE_Pressed, this, &ANZChaosVehiclePawn::CycleNextCar);
	PlayerInputComponent->BindAction(TEXT("PrevCar"), IE_Pressed, this, &ANZChaosVehiclePawn::CyclePrevCar);
	PlayerInputComponent->BindAction(TEXT("CyclePaint"), IE_Pressed, this, &ANZChaosVehiclePawn::CycleFactoryPaint);
	PlayerInputComponent->BindAction(TEXT("CycleCamera"), IE_Pressed, this, &ANZChaosVehiclePawn::CycleCameraMode);
	PlayerInputComponent->BindAction(TEXT("ToggleHeadlights"), IE_Pressed, this, &ANZChaosVehiclePawn::ToggleHeadlights);
	PlayerInputComponent->BindAction(TEXT("ResetVehicle"), IE_Pressed, this, &ANZChaosVehiclePawn::ResetToRoad);
	PlayerInputComponent->BindAction(TEXT("ToggleABS"), IE_Pressed, this, &ANZChaosVehiclePawn::OnToggleABS);
	PlayerInputComponent->BindAction(TEXT("ToggleTCS"), IE_Pressed, this, &ANZChaosVehiclePawn::OnToggleTCS);
	PlayerInputComponent->BindAction(TEXT("ToggleGarage"), IE_Pressed, this, &ANZChaosVehiclePawn::OnToggleGarage);
	PlayerInputComponent->BindAction(TEXT("FastTravelMenu"), IE_Pressed, this, &ANZChaosVehiclePawn::OnToggleFastTravel);
	PlayerInputComponent->BindAction(TEXT("CycleTimeOfDay"), IE_Pressed, this, &ANZChaosVehiclePawn::OnCycleTimeOfDay);
	PlayerInputComponent->BindAction(TEXT("TogglePhotoMode"), IE_Pressed, this, &ANZChaosVehiclePawn::OnTogglePhotoMode);
	PlayerInputComponent->BindKey(EKeys::F8, IE_Pressed, this, &ANZChaosVehiclePawn::OnToggleQualityPreset);
}

void ANZChaosVehiclePawn::OnThrottle(float Value)
{
	if (bAutomatedInputActive) return;
	RawThrottleInput = FMath::Clamp(Value, 0.0f, 1.0f);
}

void ANZChaosVehiclePawn::OnBrake(float Value)
{
	if (bAutomatedInputActive) return;
	RawBrakeInput = FMath::Clamp(Value, 0.0f, 1.0f);
	if (UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		Move->SetBrakeInput(RawBrakeInput);
	}
}

void ANZChaosVehiclePawn::OnSteer(float Value)
{
	if (bAutomatedInputActive) return;
	RawSteerInput = FMath::Clamp(Value, -1.0f, 1.0f);
}

void ANZChaosVehiclePawn::OnHandbrakePressed()
{
	bHandbrakeHeld = true;
	if (UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		Move->SetHandbrakeInput(true);
	}
}

void ANZChaosVehiclePawn::OnHandbrakeReleased()
{
	bHandbrakeHeld = false;
	if (UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		Move->SetHandbrakeInput(false);
	}
}

void ANZChaosVehiclePawn::OnToggleABS() { bABSEnabled = !bABSEnabled; }
void ANZChaosVehiclePawn::OnToggleTCS() { bTCSEnabled = !bTCSEnabled; }

void ANZChaosVehiclePawn::OnToggleGarage()
{
	if (ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this)))
	{
		GM->ToggleGarageUI();
	}
}

void ANZChaosVehiclePawn::OnToggleFastTravel()
{
	if (ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this)))
	{
		GM->ToggleFastTravelUI();
	}
}

void ANZChaosVehiclePawn::OnCycleTimeOfDay()
{
	if (ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this)))
	{
		GM->CycleTimeOfDayPreset();
	}
}

void ANZChaosVehiclePawn::OnTogglePhotoMode()
{
	if (ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this)))
	{
		GM->TogglePhotoMode();
	}
}

void ANZChaosVehiclePawn::OnToggleQualityPreset()
{
	if (ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this)))
	{
		GM->ToggleQualityPreset();
	}
}

void ANZChaosVehiclePawn::ApplyCarVisualMeshes(const FNZCarSpec& Spec)
{
	const bool bUseAventador = Spec.MeshAssetPath.Contains(TEXT("Aventador"));
	bActiveCarIsAventador = bUseAventador;
	const TCHAR* BodyPath = bUseAventador
		? TEXT("/Game/Vehicles/Aventador/SM_Aventador_Body.SM_Aventador_Body")
		: TEXT("/Game/Vehicles/Ferrari458/SM_Ferrari458_Body.SM_Ferrari458_Body");
	const TCHAR* WheelPath = bUseAventador
		? TEXT("/Game/Vehicles/Aventador/SM_Aventador_Wheel.SM_Aventador_Wheel")
		: TEXT("/Game/Vehicles/Ferrari458/SM_Ferrari458_Wheel.SM_Ferrari458_Wheel");

	if (UStaticMesh* BMesh = LoadObject<UStaticMesh>(nullptr, BodyPath))
	{
		if (BodyVisualMesh)
		{
			BodyVisualMesh->SetStaticMesh(BMesh);
			BodyVisualMesh->SetRelativeLocation(FVector(0.0f, 0.0f, bUseAventador ? -12.0f : -13.5f));
		}
	}
	if (UStaticMesh* WMesh = LoadObject<UStaticMesh>(nullptr, WheelPath))
	{
		if (WheelMeshFL) WheelMeshFL->SetStaticMesh(WMesh);
		if (WheelMeshFR) WheelMeshFR->SetStaticMesh(WMesh);
		if (WheelMeshBL) WheelMeshBL->SetStaticMesh(WMesh);
		if (WheelMeshBR) WheelMeshBR->SetStaticMesh(WMesh);
	}
	if (bUseAventador)
	{
		// Exact CAD hub coordinates from Lamborghini Aventador LP700-4 GLB (+10cm Z pre-comp for Chaos sag)
		WheelBaseLocations[0] = FVector( 136.1f, -85.8f, 44.4f); // FL
		WheelBaseLocations[1] = FVector( 136.1f,  85.8f, 44.4f); // FR
		WheelBaseLocations[2] = FVector(-133.9f, -82.9f, 44.4f); // BL
		WheelBaseLocations[3] = FVector(-133.9f,  82.9f, 44.4f); // BR
	}
	else
	{
		WheelBaseLocations[0] = FVector( 132.5f, -84.2f, 45.8f); // FL
		WheelBaseLocations[1] = FVector( 132.5f,  82.9f, 46.0f); // FR
		WheelBaseLocations[2] = FVector(-132.5f, -82.1f, 45.8f); // BL
		WheelBaseLocations[3] = FVector(-132.5f,  82.4f, 45.8f); // BR
	}
	UStaticMeshComponent* WComps[4] = { WheelMeshFL, WheelMeshFR, WheelMeshBL, WheelMeshBR };
	for (int32 i = 0; i < 4; ++i)
	{
		if (WComps[i]) WComps[i]->SetRelativeLocation(WheelBaseLocations[i]);
	}
}

void ANZChaosVehiclePawn::SelectCarByIndex(int32 NewIndex)
{
	const TArray<FNZCarSpec>& All = FNZCarCatalog::GetAllCars();
	if (All.Num() == 0) return;

	ActiveCarIndex = ((NewIndex % All.Num()) + All.Num()) % All.Num();
	ActivePaintIndex = 0;
	const FNZCarSpec& Spec = All[ActiveCarIndex];

	ApplyCarVisualMeshes(Spec);
	ApplyCarPhysicsTuning(Spec);
	ApplyCarPaintMaterial(Spec);

	if (ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this)))
	{
		GM->PushBanner(
			Spec.DisplayName(),
			FString::Printf(TEXT("%s  |  PI %d  |  %.0f HP  |  %s"),
				*Spec.Category, Spec.PIRating, Spec.Horsepower,
				Spec.Drivetrain == ENZDrivetrain::AWD ? TEXT("AWD") : TEXT("RWD"))
		);
	}
}

void ANZChaosVehiclePawn::CycleNextCar() { SelectCarByIndex(ActiveCarIndex + 1); }
void ANZChaosVehiclePawn::CyclePrevCar() { SelectCarByIndex(ActiveCarIndex - 1); }

void ANZChaosVehiclePawn::CycleFactoryPaint()
{
	const FNZCarSpec& Spec = GetActiveCarSpec();
	if (Spec.Paints.Num() == 0) return;
	ActivePaintIndex = (ActivePaintIndex + 1) % Spec.Paints.Num();
	ApplyCarPaintMaterial(Spec);
}

void ANZChaosVehiclePawn::ApplyCarPhysicsTuning(const FNZCarSpec& Spec)
{
	if (UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		Move->Mass = Spec.MassKg;
		// Compensate Chaos drivetrain/tire losses so 830 HP Ferrari achieves authentic 2.9s 0-100 kph & 330 kph top speed!
		Move->EngineSetup.MaxTorque = Spec.PeakTorqueNm * 1.55f;
		Move->EngineSetup.MaxRPM = Spec.RedlineRPM;
		Move->TransmissionSetup.ChangeUpRPM = Spec.RedlineRPM * 0.87f;
		Move->DifferentialSetup.DifferentialType = (Spec.Drivetrain == ENZDrivetrain::AWD)
			? EVehicleDifferential::AllWheelDrive
			: EVehicleDifferential::RearWheelDrive;
		Move->DifferentialSetup.FrontRearSplit = Spec.FrontTorqueRatio;
		Move->RecreatePhysicsState();
	}
	// Plant center of mass low like a true mid-engine supercar (prevents roll/tipping on hard alpine switchbacks!)
	if (UPrimitiveComponent* RootPrim = Cast<UPrimitiveComponent>(GetRootComponent()))
	{
		RootPrim->SetCenterOfMass(FVector(12.0f, 0.0f, -34.0f));
	}
}

void ANZChaosVehiclePawn::ApplyCarPaintMaterial(const FNZCarSpec& Spec)
{
	if (Spec.Paints.Num() == 0) return;
	const FNZPaintOption& Opt = Spec.Paints[ActivePaintIndex % Spec.Paints.Num()];

	// Apply live metallic clearcoat Paint Tint to SM_SportsCar's MI_SportsCarBody material slot!
	if (BodyVisualMesh)
	{
		const int32 NumMats = BodyVisualMesh->GetNumMaterials();
		for (int32 i = 0; i < NumMats; ++i)
		{
			UMaterialInterface* Mat = BodyVisualMesh->GetMaterial(i);
			if (!Mat) continue;
			const FString Name = Mat->GetName().ToLower();
			if (Name.Contains(TEXT("body")) || Name.Contains(TEXT("paint")) || Name.Contains(TEXT("carbase")))
			{
				UMaterialInstanceDynamic* MID = BodyVisualMesh->CreateAndSetMaterialInstanceDynamic(i);
				if (MID)
				{
					MID->SetVectorParameterValue(TEXT("Paint Tint"), Opt.Color);
					MID->SetVectorParameterValue(TEXT("PaintColor"), Opt.Color);
					MID->SetVectorParameterValue(TEXT("BaseColor"), Opt.Color);
					PaintMID = MID;
				}
			}
		}
	}
}

void ANZChaosVehiclePawn::CycleCameraMode()
{
	bFreeCameraActive = false;
	CameraMode = (CameraMode + 1) % 5;
}

void ANZChaosVehiclePawn::SetFreeCamera(FVector WorldLoc, FRotator WorldRot, float FovDeg)
{
	bFreeCameraActive = true;
	FreeCamWorldLoc = WorldLoc;
	FreeCamWorldRot = WorldRot;
	FreeCamFov = FovDeg;
	if (SpringArm)
	{
		SpringArm->TargetArmLength = 0.0f;
		SpringArm->SetWorldLocationAndRotation(WorldLoc, WorldRot);
	}
	if (ChaseCamera)
	{
		ChaseCamera->SetFieldOfView(FovDeg);
	}
}

void ANZChaosVehiclePawn::ClearFreeCamera()
{
	bFreeCameraActive = false;
}

void ANZChaosVehiclePawn::SnapCameraInstant()
{
	UpdateCameraForMode(10.0f);
}

void ANZChaosVehiclePawn::UpdateCameraForMode(float DeltaSeconds)
{
	if (bFreeCameraActive)
	{
		if (SpringArm)
		{
			SpringArm->TargetArmLength = 0.0f;
			SpringArm->SetWorldLocationAndRotation(FreeCamWorldLoc, FreeCamWorldRot);
		}
		if (ChaseCamera) ChaseCamera->SetFieldOfView(FreeCamFov);
		if (DriverVisualMesh) DriverVisualMesh->SetVisibility(!bActiveCarIsAventador);
		return;
	}
	const float SpeedAlpha = FMath::Clamp(GetSpeedKph() / 300.0f, 0.0f, 1.0f);
	const float CornerYaw = (CameraMode <= 1) ? (SmoothedSteerInput * 6.5f * FMath::Clamp(GetSpeedKph() / 60.0f, 0.0f, 1.0f)) : 0.0f;
	const float AccelPull = RawThrottleInput * SpeedAlpha * 42.0f;
	float TargetArm = 540.0f + AccelPull;
	FVector TargetLoc(0.0f, 0.0f, 118.0f);
	FRotator TargetRot(-6.2f, CornerYaw, 0.0f);
	float TargetFOV = 78.0f + SpeedAlpha * 14.0f;

	switch (CameraMode)
	{
	case 0: // Chase Far (Forza Horizon low wide hero framing — full car + tires + diffuser + towering Alps!)
		TargetArm = 540.0f + AccelPull;
		TargetLoc = FVector(0.0f, 0.0f, 118.0f);
		TargetRot = FRotator(-6.2f, CornerYaw, 0.0f);
		break;
	case 1: // Chase Close
		TargetArm = 415.0f + AccelPull * 0.6f;
		TargetLoc = FVector(0.0f, 0.0f, 108.0f);
		TargetRot = FRotator(-5.2f, CornerYaw * 0.7f, 0.0f);
		TargetFOV += 3.0f;
		break;
	case 2: // Bonnet / Hood Cam
		TargetArm = 0.0f;
		TargetLoc = FVector(55.0f, 0.0f, 108.0f);
		TargetRot = FRotator(-2.0f, 0.0f, 0.0f);
		TargetFOV += 5.0f;
		break;
	case 3: // Low Dramatic Rear-3/4 Hero Showcase
		TargetArm = 490.0f;
		TargetLoc = FVector(25.0f, 0.0f, 96.0f);
		TargetRot = FRotator(-5.0f, -28.0f, 0.0f);
		TargetFOV = 64.0f;
		break;
	case 4: // Cockpit Driver Eye Camera (LHD driver seat looking cleanly through windscreen over steering wheel & yellow rev counter!)
		TargetArm = 0.0f;
		TargetLoc = bActiveCarIsAventador ? FVector(22.0f, -40.0f, 83.5f) : FVector(14.0f, -34.6f, 92.5f);
		TargetRot = FRotator(-3.5f, 0.0f, 0.0f);
		TargetFOV = 74.0f;
		break;
	case 5: // Front 3/4 Showcase
		TargetArm = 515.0f;
		TargetLoc = FVector(10.0f, 0.0f, 86.0f);
		TargetRot = FRotator(-5.0f, 146.0f, 0.0f);
		TargetFOV = 52.0f;
		break;
	case 6: // Side Profile Showcase
		TargetArm = 540.0f;
		TargetLoc = FVector(0.0f, 0.0f, 82.0f);
		TargetRot = FRotator(-3.0f, 90.0f, 0.0f);
		TargetFOV = 52.0f;
		break;
	default: // Wheel & Caliper Close-Up Showcase (clean exterior side-on angle framing front-right wheel, tire & caliper!)
		TargetArm = 135.0f;
		TargetLoc = bActiveCarIsAventador ? FVector(136.0f, 86.0f, 36.0f) : FVector(132.5f, 83.0f, 38.0f);
		TargetRot = FRotator(-3.5f, -90.0f, 0.0f);
		TargetFOV = 46.0f;
		break;
	}

	if (DriverVisualMesh)
	{
		DriverVisualMesh->SetVisibility(!bActiveCarIsAventador && CameraMode != 2 && CameraMode != 4);
	}

	SpringArm->TargetArmLength = FMath::FInterpTo(SpringArm->TargetArmLength, TargetArm, DeltaSeconds, 6.5f);
	SpringArm->SetRelativeLocation(FMath::VInterpTo(SpringArm->GetRelativeLocation(), TargetLoc, DeltaSeconds, 6.5f));
	SpringArm->SetRelativeRotation(FMath::RInterpTo(SpringArm->GetRelativeRotation(), TargetRot, DeltaSeconds, 6.0f));
	ChaseCamera->SetFieldOfView(FMath::FInterpTo(ChaseCamera->FieldOfView, TargetFOV, DeltaSeconds, 5.5f));
}

void ANZChaosVehiclePawn::ToggleHeadlights()
{
	bHeadlightsOn = !bHeadlightsOn;
	const float Intensity = bHeadlightsOn ? 380000.0f : 0.0f;
	if (LeftHeadlight)
	{
		LeftHeadlight->SetIntensity(Intensity);
		LeftHeadlight->SetRelativeRotation(FRotator(-2.2f, 0.0f, 0.0f));
		LeftHeadlight->SetOuterConeAngle(28.0f);
	}
	if (RightHeadlight)
	{
		RightHeadlight->SetIntensity(Intensity);
		RightHeadlight->SetRelativeRotation(FRotator(-2.2f, 0.0f, 0.0f));
		RightHeadlight->SetOuterConeAngle(28.0f);
	}
	// Illuminate rear ruby LED tail rings, license plate & cockpit gauges at dusk/night!
	if (BodyVisualMesh)
	{
		const float NightBoost = bHeadlightsOn ? 18.0f : 0.0f;
		for (int32 i = 0; i < BodyVisualMesh->GetNumMaterials(); ++i)
		{
			if (UMaterialInterface* M = BodyVisualMesh->GetMaterial(i))
			{
				const FString MN = M->GetName().ToLower();
				if (MN.Contains(TEXT("taillight")) || MN.Contains(TEXT("led")) || MN.Contains(TEXT("gauge")) || MN.Contains(TEXT("plate")))
				{
					if (UMaterialInstanceDynamic* MID = BodyVisualMesh->CreateAndSetMaterialInstanceDynamic(i))
					{
						MID->SetScalarParameterValue(TEXT("EmissiveBoost"), MN.Contains(TEXT("plate")) ? (bHeadlightsOn ? 0.55f : 0.0f) : NightBoost);
					}
				}
			}
		}
	}
}

void ANZChaosVehiclePawn::ResetToRoad()
{
	TeleportToLocation(LastSafeLocation + FVector(0, 0, 80.0f), LastSafeRotation.Yaw);
}

void ANZChaosVehiclePawn::TeleportToLocation(FVector LocationCm, float YawDeg)
{
	FVector Dest = LocationCm + FVector(0, 0, 20.0f);
	FHitResult Hit;
	FCollisionQueryParams Params;
	Params.AddIgnoredActor(this);
	if (GetWorld() && GetWorld()->LineTraceSingleByChannel(Hit, FVector(LocationCm.X, LocationCm.Y, LocationCm.Z + 8000.0f), FVector(LocationCm.X, LocationCm.Y, LocationCm.Z - 20000.0f), ECC_WorldStatic, Params))
	{
		Dest = Hit.ImpactPoint + FVector(0, 0, 12.0f);
	}
	SetActorLocationAndRotation(Dest, FRotator(0.0f, YawDeg, 0.0f), false, nullptr, ETeleportType::TeleportPhysics);
	if (UPrimitiveComponent* RootPrim = Cast<UPrimitiveComponent>(GetRootComponent()))
	{
		RootPrim->SetPhysicsLinearVelocity(FVector::ZeroVector);
		RootPrim->SetPhysicsAngularVelocityInDegrees(FVector::ZeroVector);
	}
}

float ANZChaosVehiclePawn::GetSpeedKph() const
{
	// 1 UU/s = 1 cm/s -> 0.036 kph
	return GetVelocity().Size2D() * 0.036f;
}

float ANZChaosVehiclePawn::GetEngineRPM() const
{
	if (const UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		return FMath::Max(Move->GetEngineRotationSpeed(), 850.0f);
	}
	return 850.0f;
}

int32 ANZChaosVehiclePawn::GetCurrentGear() const
{
	if (const UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		return Move->GetCurrentGear();
	}
	return 1;
}

const FNZCarSpec& ANZChaosVehiclePawn::GetActiveCarSpec() const
{
	const TArray<FNZCarSpec>& All = FNZCarCatalog::GetAllCars();
	return All[FMath::Clamp(ActiveCarIndex, 0, All.Num() - 1)];
}
