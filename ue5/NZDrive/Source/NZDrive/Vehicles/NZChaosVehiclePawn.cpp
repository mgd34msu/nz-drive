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
#include "Engine/Texture.h"
#include "Engine/TextureLightProfile.h"
#include "Engine/CanvasRenderTarget2D.h"
#include "Engine/TextureRenderTarget2D.h"
#include "Components/SceneCaptureComponent2D.h"
#include "Engine/Canvas.h"
#include "Engine/Font.h"
#include "Engine/Engine.h"
#include "Engine/SkeletalMesh.h"
#include "UObject/ConstructorHelpers.h"
#include "Kismet/GameplayStatics.h"
#include "EngineUtils.h"
#include "Engine/DirectionalLight.h"

namespace
{
	const FName WheelBoneNames[4] = { FName("Phys_Wheel_FL"), FName("Phys_Wheel_FR"), FName("Phys_Wheel_BL"), FName("Phys_Wheel_BR") };
}

ANZChaosVehiclePawn::ANZChaosVehiclePawn()
{
	PrimaryActorTick.bCanEverTick = true;

	// Epic's rigged Chaos SportsCar skeletal mesh is only the physics rig (wheel bones); every visible part is a static mesh
	// from the data-driven garage (FNZCarCatalog) attached below.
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
		SkelMesh->SetRenderInMainPass(false);
		SkelMesh->SetCastShadow(false);
	}

	BodyVisualMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("BodyVisualMesh"));
	BodyVisualMesh->SetupAttachment(GetMesh(), FName("Root"));
	BodyVisualMesh->SetRelativeLocation(FVector(0.0f, 0.0f, -3.0f));
	BodyVisualMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	BodyVisualMesh->SetCastShadow(true);

	DriverVisualMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("DriverVisualMesh"));
	DriverVisualMesh->SetupAttachment(BodyVisualMesh);
	DriverVisualMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	DriverVisualMesh->SetCastShadow(true);

	DriverFPVisualMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("DriverFPVisualMesh"));
	DriverFPVisualMesh->SetupAttachment(BodyVisualMesh);
	DriverFPVisualMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	DriverFPVisualMesh->SetCastShadow(true);
	DriverFPVisualMesh->SetVisibility(false);

	GlassVisualMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("GlassVisualMesh"));
	GlassVisualMesh->SetupAttachment(BodyVisualMesh);
	GlassVisualMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	GlassVisualMesh->SetCastShadow(false);
	GlassVisualMesh->SetVisibility(false);

	for (int32 i = 0; i < 4; ++i)
	{
		WheelBaseLocations[i] = FVector(i < 2 ? 132.5f : -132.5f, (i % 2) ? 83.0f : -83.0f, 35.8f);
	}
	auto MakeVis = [&](const TCHAR* CompName, int32 Idx) -> UStaticMeshComponent*
	{
		UStaticMeshComponent* W = CreateDefaultSubobject<UStaticMeshComponent>(CompName);
		W->SetupAttachment(BodyVisualMesh);
		W->SetRelativeLocation(WheelBaseLocations[Idx]);
		W->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		W->SetCastShadow(true);
		return W;
	};
	WheelMeshFL = MakeVis(TEXT("WheelMeshFL"), 0);
	WheelMeshFR = MakeVis(TEXT("WheelMeshFR"), 1);
	WheelMeshBL = MakeVis(TEXT("WheelMeshBL"), 2);
	WheelMeshBR = MakeVis(TEXT("WheelMeshBR"), 3);
	CaliperMeshFL = MakeVis(TEXT("CaliperMeshFL"), 0);
	CaliperMeshFR = MakeVis(TEXT("CaliperMeshFR"), 1);
	CaliperMeshBL = MakeVis(TEXT("CaliperMeshBL"), 2);
	CaliperMeshBR = MakeVis(TEXT("CaliperMeshBR"), 3);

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

	// Headlights: a concentrated low-beam "hot spot" aimed just below the horizon plus a wide, dimmer spread beam
	// that lights the near road and verges. Positioned at the lamp units from the car data in ApplyCarVisualMeshes.
	auto SetupSpot = [this](const TCHAR* Name, float SideY, float Inner, float Outer, float PitchDeg)
	{
		USpotLightComponent* Light = CreateDefaultSubobject<USpotLightComponent>(Name);
		Light->SetupAttachment(BodyVisualMesh);
		Light->SetRelativeLocation(FVector(200.0f, SideY, 65.0f));
		Light->SetRelativeRotation(FRotator(PitchDeg, 0.0f, 0.0f));
		Light->SetIntensityUnits(ELightUnits::Candelas);
		Light->SetIntensity(0.0f);
		Light->SetAttenuationRadius(9000.0f);
		Light->SetInnerConeAngle(Inner);
		Light->SetOuterConeAngle(Outer);
		Light->SetSourceRadius(3.0f);
		Light->SetSoftSourceRadius(0.0f);
		Light->SetCastShadows(false);
		Light->SetVolumetricScatteringIntensity(0.0f);
		Light->SetLightColor(FLinearColor(1.0f, 0.97f, 0.92f));
		Light->SetVisibility(false);
		return Light;
	};
	LeftHeadlight = SetupSpot(TEXT("LeftHeadlight"), -65.0f, 6.0f, 18.0f, -1.1f);
	RightHeadlight = SetupSpot(TEXT("RightHeadlight"), 65.0f, 6.0f, 18.0f, -1.1f);
	LeftHeadlightSpread = SetupSpot(TEXT("LeftHeadlightSpread"), -65.0f, 22.0f, 44.0f, -6.0f);
	RightHeadlightSpread = SetupSpot(TEXT("RightHeadlightSpread"), 65.0f, 22.0f, 44.0f, -6.0f);

	// Brake lamps throw a little red light on the road behind ONLY while braking.
	auto SetupBrakeLight = [this](const TCHAR* Name, float SideY)
	{
		UPointLightComponent* BL = CreateDefaultSubobject<UPointLightComponent>(Name);
		BL->SetupAttachment(BodyVisualMesh);
		BL->SetRelativeLocation(FVector(-215.0f, SideY, 80.0f));
		BL->SetIntensity(0.0f);
		BL->SetAttenuationRadius(260.0f);
		BL->SetSourceRadius(6.0f);
		BL->SetLightColor(FLinearColor(1.0f, 0.04f, 0.02f));
		BL->SetCastShadows(false);
		BL->SetVisibility(false);
		return BL;
	};
	LeftBrakeLight = SetupBrakeLight(TEXT("LeftBrakeLight"), -64.0f);
	RightBrakeLight = SetupBrakeLight(TEXT("RightBrakeLight"), 64.0f);

	EngineAudio = CreateDefaultSubobject<UNZVehicleAudioComponent>(TEXT("EngineAudio"));
	EngineAudio->SetupAttachment(GetRootComponent());

	if (UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		Move->bReverseAsBrake = true;
		Move->DragCoefficient = 0.33f;
		Move->DownforceCoefficient = 0.55f;
		Move->ChassisWidth = 192.0f;
		Move->ChassisHeight = 120.0f;
		Move->bLegacyWheelFrictionPosition = false;

		Move->WheelSetups.SetNum(4);
		Move->WheelSetups[0].WheelClass = UNZWheelFront::StaticClass();
		Move->WheelSetups[0].BoneName = WheelBoneNames[0];
		Move->WheelSetups[1].WheelClass = UNZWheelFront::StaticClass();
		Move->WheelSetups[1].BoneName = WheelBoneNames[1];
		Move->WheelSetups[2].WheelClass = UNZWheelRear::StaticClass();
		Move->WheelSetups[2].BoneName = WheelBoneNames[2];
		Move->WheelSetups[3].WheelClass = UNZWheelRear::StaticClass();
		Move->WheelSetups[3].BoneName = WheelBoneNames[3];

		Move->EngineSetup.MaxTorque = 700.0f;
		Move->EngineSetup.MaxRPM = 8500.0f;
		Move->EngineSetup.EngineIdleRPM = 1000.0f;
		Move->EngineSetup.EngineBrakeEffect = 0.24f;
		Move->EngineSetup.EngineRevUpMOI = 0.85f;
		Move->EngineSetup.EngineRevDownRate = 1200.0f;
		// A torque curve MUST exist when Chaos first builds the vehicle, or it permanently disables the engine and
		// gearbox (bMechanicalSimEnabled=false: no gears, idle revs, car only coasts). Per-car curve set later.
		{
			FRichCurve* C = Move->EngineSetup.TorqueCurve.GetRichCurve();
			C->Reset();
			C->AddKey(1000.0f, 0.75f);
			C->AddKey(5000.0f, 1.0f);
			C->AddKey(8500.0f, 0.85f);
		}
		Move->bMechanicalSimEnabled = true;

		Move->TransmissionSetup.bUseAutomaticGears = true;
		Move->TransmissionSetup.bUseAutoReverse = true;
		Move->TransmissionSetup.GearChangeTime = 0.08f;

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
	SelectCarByIndex(ActiveCarIndex);
	ApplyHeadlampPattern();
}

UStaticMeshComponent* ANZChaosVehiclePawn::WheelComp(int32 i) const
{
	switch (i) { case 0: return WheelMeshFL; case 1: return WheelMeshFR; case 2: return WheelMeshBL; default: return WheelMeshBR; }
}

UStaticMeshComponent* ANZChaosVehiclePawn::CaliperComp(int32 i) const
{
	switch (i) { case 0: return CaliperMeshFL; case 1: return CaliperMeshFR; case 2: return CaliperMeshBL; default: return CaliperMeshBR; }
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

	SlipAngleDeg = (HorizSpeed > 250.0f) ? FMath::Abs(FMath::RadiansToDegrees(FMath::Atan2(VLat, FMath::Max(FMath::Abs(VFwd), 200.0f)))) : 0.0f;

	// 1. Buoyancy + hydrodynamic drag in Lake Wakatipu / Lake Hayes
	float WaterSurfaceZ = -1e9f;
	{
		float WZ = 0.0f;
		if (GetWaterSurfaceZ(Loc, WZ)) WaterSurfaceZ = WZ;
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
		const float WaveOsc = FMath::Sin(TimeSec * 2.2f + Loc.X * 0.0045f + Loc.Y * 0.003f) * 0.045f;
		const float BuoyForceZ = MassKg * 980.0f * FMath::Clamp(SubFrac * 1.05f + WaveOsc, 0.0f, 1.22f);
		const float HeaveDampZ = -Vel.Z * MassKg * (4.8f * FMath::Clamp(SubFrac, 0.25f, 1.0f));
		RootPrim->AddForce(FVector(0.0f, 0.0f, BuoyForceZ + HeaveDampZ));
		const float SpeedMag = Vel.Size();
		if (SpeedMag > 1.0f)
		{
			const float SpeedMs = SpeedMag * 0.01f;
			const float DragAccelCms2 = (0.40f * SpeedMs + 0.065f * SpeedMs * SpeedMs) * 100.0f;
			RootPrim->AddForce(-Vel.GetSafeNormal() * (MassKg * DragAccelCms2 * FMath::Clamp(SubFrac, 0.20f, 1.0f)));
		}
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

	// 2. Ground / airtime detection
	FHitResult Hit;
	const FVector Start = Loc + FVector(0, 0, 50.0f);
	const FVector End = Start - FVector(0, 0, 140.0f);
	FCollisionQueryParams Params;
	Params.AddIgnoredActor(this);
	const bool bGrounded = GetWorld()->LineTraceSingleByChannel(Hit, Start, End, ECC_Visibility, Params);
	if (bGrounded)
	{
		AirborneSeconds = 0.0f;
		float WZ = 0.0f;
		if (!bInWater && !(GetWaterSurfaceZ(Loc, WZ) && Loc.Z < WZ + 200.0f))
		{
			LastSafeLocation = Loc;
			LastSafeRotation = FRotator(0.0f, GetActorRotation().Yaw, 0.0f);
		}
	}
	else
	{
		AirborneSeconds += DeltaSeconds;
	}

	// 3. Steering smoothing, stability assist, downforce, and wheel / body visuals that follow the physics wheels
	if (UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		const float TurnInRate = FMath::Lerp(5.4f, 3.2f, FMath::Clamp(SpeedKph / 240.0f, 0.0f, 1.0f));
		const bool bReturning = (FMath::Abs(RawSteerInput) < 0.05f) || (RawSteerInput * SmoothedSteerInput < 0.0f);
		const float SteerRate = bAutomatedInputActive ? 8.0f : (bReturning ? 9.5f : TurnInRate);
		SmoothedSteerInput = FMath::FInterpConstantTo(SmoothedSteerInput, RawSteerInput, DeltaSeconds, SteerRate);
		Move->SetSteeringInput(SmoothedSteerInput);
		Move->SetThrottleInput((bInWater && SubmergedCm > 75.0f) ? 0.0f : RawThrottleInput);

		if (bGrounded && !bInWater && RootPrim && RootPrim->IsSimulatingPhysics())
		{
			const float MassKg = FMath::Max(RootPrim->GetMass(), 1000.0f);
			const float SpeedMs = HorizSpeed * 0.01f;
			RootPrim->AddForce(-GetActorUpVector() * (MassKg * 0.16f * SpeedMs * SpeedMs));
			if (!bHandbrakeHeld && bTCSEnabled && HorizSpeed > 550.0f)
			{
				const FVector AngVel = RootPrim->GetPhysicsAngularVelocityInRadians();
				const float SlipRatio = FMath::Clamp((SlipAngleDeg - 8.0f) / 22.0f, 0.0f, 1.0f);
				if (SlipRatio > 0.0f)
				{
					RootPrim->AddForce(-Right * VLat * MassKg * (1.8f * SlipRatio));
				}
				const float YawDamp = FMath::Clamp(1.0f - (2.4f + 3.2f * SlipRatio) * DeltaSeconds, 0.72f, 1.0f);
				RootPrim->SetPhysicsAngularVelocityInRadians(FVector(AngVel.X * 0.96f, AngVel.Y * 0.96f, AngVel.Z * YawDamp));
			}
		}

		// Body sits on the mean contact plane of the four physics wheels (slowly filtered); each wheel follows its own
		// suspension travel relative to that, so tyres always meet the road and arch gaps stay as modelled.
		float SuspOff[4] = { 0.f, 0.f, 0.f, 0.f };
		float ContactZ = 0.0f;
		const int32 NW = FMath::Min(4, Move->Wheels.Num());
		for (int32 i = 0; i < NW; ++i)
		{
			if (Move->Wheels[i]) SuspOff[i] = FMath::Clamp(Move->Wheels[i]->GetSuspensionOffset(), -10.0f, 10.0f);
			ContactZ += PhysAxleZ[i] + SuspOff[i] - WheelRadiusCm[i];
		}
		if (NW == 4)
		{
			ContactZ *= 0.25f;
			BodyZ = bBodyZInit ? FMath::FInterpTo(BodyZ, ContactZ, DeltaSeconds, 2.0f) : ContactZ;
			bBodyZInit = true;
			BodyVisualMesh->SetRelativeLocation(FVector(0.0f, 0.0f, BodyZ));
		}
		const float RollDeltaDeg = (VFwd / FMath::Max(WheelRadiusCm[0], 20.0f)) * (180.0f / PI) * DeltaSeconds;
		for (int32 i = 0; i < NW; ++i)
		{
			UStaticMeshComponent* W = WheelComp(i);
			if (!W || !Move->Wheels[i]) continue;
			WheelSpinDeg[i] = FMath::Fmod(WheelSpinDeg[i] - RollDeltaDeg * (WheelRadiusCm[0] / FMath::Max(WheelRadiusCm[i], 20.0f)), 360.0f);
			const float SteerDeg = (i < 2) ? Move->Wheels[i]->GetSteerAngle() : 0.0f;
			float WheelZ = (PhysAxleZ[i] + SuspOff[i]) - BodyZ;
			// Visual contact: sit the tyre on the actual road surface under it (within the suspension's travel), so the
			// tyre never sinks into or floats above the road whatever the physics rig's radius bookkeeping says.
			{
				const FTransform BT = BodyVisualMesh->GetComponentTransform();
				const FVector HubW = BT.TransformPosition(FVector(WheelBaseLocations[i].X, WheelBaseLocations[i].Y, WheelZ));
				FHitResult WH;
				FCollisionQueryParams WP(FName(TEXT("NZWheelContact")), true, this);
				if (GetWorld()->LineTraceSingleByChannel(WH, HubW + FVector(0, 0, 60.0f), HubW - FVector(0, 0, WheelRadiusCm[i] + 40.0f), ECC_Visibility, WP))
				{
					const float Want = BT.InverseTransformPosition(WH.ImpactPoint + FVector(0, 0, WheelRadiusCm[i])).Z;
					WheelZ = FMath::Clamp(Want, WheelZ - 9.0f, WheelZ + 9.0f);
				}
			}
			const FVector WLoc(WheelBaseLocations[i].X, WheelBaseLocations[i].Y, WheelZ);
			W->SetRelativeLocationAndRotation(WLoc, FRotator(WheelSpinDeg[i], SteerDeg, 0.0f));
			if (UStaticMeshComponent* C = CaliperComp(i))
			{
				C->SetRelativeLocationAndRotation(WLoc, FRotator(0.0f, SteerDeg, 0.0f));
			}
		}
	}

	if (EngineAudio)
	{
		const bool bHydro = (bInWater && WaterDepthCm > 75.0f);
		EngineAudio->UpdateTelemetry(GetEngineRPM(), RawThrottleInput, SpeedKph, SlipAngleDeg, WaterDepthCm, bHydro);
	}

	UpdateLampState(false);
	TickLiveInstruments(DeltaSeconds);
	ClusterTimer += DeltaSeconds;
	if (ClusterRT && ClusterTimer > 0.05f)
	{
		ClusterTimer = 0.0f;
		ClusterRT->UpdateResource();
	}
	UpdateCameraForMode(DeltaSeconds);
}

void ANZChaosVehiclePawn::SetupLiveInstruments(const FNZCarSpec& Spec)
{
	for (UStaticMeshComponent* C : NeedleComps) if (C) C->DestroyComponent();
	NeedleComps.Reset();
	for (USceneCaptureComponent2D* C : MirrorCaptures) if (C) C->DestroyComponent();
	MirrorCaptures.Reset();

	for (const FNZNeedleSpec& N : Spec.Needles)
	{
		UStaticMesh* M = LoadObject<UStaticMesh>(nullptr, *N.Mesh);
		if (!M) continue;
		UStaticMeshComponent* C = NewObject<UStaticMeshComponent>(this);
		C->SetStaticMesh(M);
		C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		C->SetCastShadow(false);
		C->SetupAttachment(BodyVisualMesh);
		C->RegisterComponent();
		C->SetRelativeLocation(N.Pivot);
		NeedleComps.Add(C);
	}

	const TArray<FName> SlotNames = BodyVisualMesh->GetMaterialSlotNames();
	for (const FNZMirrorSpec& Mi : Spec.Mirrors)
	{
		const int32 SlotIdx = SlotNames.IndexOfByKey(FName(*Mi.Slot));
		if (SlotIdx == INDEX_NONE) continue;
		UTextureRenderTarget2D* RT = NewObject<UTextureRenderTarget2D>(this);
		RT->ClearColor = FLinearColor(0.35f, 0.40f, 0.48f); // NZ_PATCH_P2
		RT->InitAutoFormat(512, FMath::Clamp(FMath::RoundToInt(512.0f * Mi.Height / FMath::Max(Mi.Width, 1.0f)), 96, 512));
		RT->UpdateResourceImmediate(true);
		USceneCaptureComponent2D* Cap = NewObject<USceneCaptureComponent2D>(this);
		Cap->SetupAttachment(BodyVisualMesh);
		Cap->RegisterComponent();
		// reflect the eye->mirror ray about the glass normal: that is where the mirror looks
		const FVector Eye = Spec.CockpitEyeCm;
		const FVector In = (Mi.Centre - Eye).GetSafeNormal();
		const FVector Out = In - 2.0f * FVector::DotProduct(In, Mi.Normal) * Mi.Normal;
		Cap->SetRelativeLocation(Mi.Centre);
		Cap->SetRelativeRotation(Out.Rotation());
		Cap->FOVAngle = FMath::Clamp(2.0f * FMath::RadiansToDegrees(FMath::Atan(0.5f * Mi.Width / FMath::Max(FVector::Dist(Eye, Mi.Centre), 10.0f))) * 1.6f, 20.0f, 70.0f);
		Cap->TextureTarget = RT;
		Cap->CaptureSource = ESceneCaptureSource::SCS_FinalColorLDR;
		Cap->bCaptureEveryFrame = false;
		Cap->bCaptureOnMovement = false;
		Cap->HiddenComponents.Add(DriverVisualMesh);
		Cap->HiddenComponents.Add(DriverFPVisualMesh);
		MirrorCaptures.Add(Cap);
		Cap->CaptureScene();
		if (UMaterialInstanceDynamic* MID = BodyVisualMesh->CreateAndSetMaterialInstanceDynamic(SlotIdx))
		{
			MID->SetTextureParameterValue(TEXT("BaseTex"), RT);
			MID->SetTextureParameterValue(TEXT("EmissiveTex"), RT);
		}
	}

	ReadoutRTs.Reset();
	for (const FString& Kind : Spec.Readouts)
	{
		const int32 SlotIdx = SlotNames.IndexOfByKey(FName(*(TEXT("readout_") + Kind)));
		if (SlotIdx == INDEX_NONE) continue;
		UCanvasRenderTarget2D* RT = UCanvasRenderTarget2D::CreateCanvasRenderTarget2D(this, UCanvasRenderTarget2D::StaticClass(), 256, 128);
		if (!RT) continue;
		if (Kind == TEXT("gear")) RT->OnCanvasRenderTargetUpdate.AddDynamic(this, &ANZChaosVehiclePawn::DrawReadoutGear);
		else RT->OnCanvasRenderTargetUpdate.AddDynamic(this, &ANZChaosVehiclePawn::DrawReadoutSpeed);
		ReadoutRTs.Add(RT);
		if (UMaterialInstanceDynamic* MID = BodyVisualMesh->CreateAndSetMaterialInstanceDynamic(SlotIdx))
		{
			MID->SetTextureParameterValue(TEXT("BaseTex"), RT);
			MID->SetTextureParameterValue(TEXT("EmissiveTex"), RT);
		}
		RT->UpdateResource();
	}
}

void ANZChaosVehiclePawn::TickLiveInstruments(float DeltaSeconds)
{
	const FNZCarSpec& Spec = GetActiveCarSpec();
	const float Rpm = GetEngineRPM();
	const float Kph = GetSpeedKph();
	for (int32 i = 0; i < NeedleComps.Num() && i < Spec.Needles.Num(); ++i)
	{
		const FNZNeedleSpec& N = Spec.Needles[i];
		float V = 0.5f * (N.MinValue + N.MaxValue);           // temps and pressures sit mid-scale when warm
		if (N.Kind == TEXT("speed")) V = Kph;
		else if (N.Kind == TEXT("rpm")) V = Rpm;
		else if (N.Kind == TEXT("steer")) V = SmoothedSteerInput;
		else if (N.Kind == TEXT("fuel")) V = N.MinValue + 0.7f * (N.MaxValue - N.MinValue);
		const float A = FMath::Lerp(N.MinAngle, N.MaxAngle, FMath::Clamp((V - N.MinValue) / FMath::Max(N.MaxValue - N.MinValue, 1e-3f), 0.0f, 1.0f));
		// Contract: positive angle = clockwise as seen by the driver, axis pointing towards the driver. In Unreal's
		// left-handed space a positive quaternion angle turns clockwise when viewed from the axis tip.
		if (NeedleComps[i]) NeedleComps[i]->SetRelativeRotation(FQuat(N.Axis, FMath::DegreesToRadians(A)));
	}
	const bool bInside = (CameraMode == 4);
	// Each mirror capture is a full extra scene render. Showcase: every mirror every frame in the cockpit.
	// Playable: one mirror per frame in rotation, with a 300 m draw distance and cheaper LODs. Outside the cockpit:
	// one mirror every 10th frame (wing mirrors are visible from the chase camera).
	static int32 MirrorTick = 0;
	++MirrorTick;
	if (!bMirrorsEnabled) return;
	const ANZHorizonGameMode* GMq = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this));
	const bool bShowcaseQ = GMq && GMq->bShowcaseQualityActive;
	for (int32 mi = 0; mi < MirrorCaptures.Num(); ++mi)
	{
		USceneCaptureComponent2D* C = MirrorCaptures[mi];
		if (!C) continue;
		C->MaxViewDistanceOverride = bShowcaseQ ? -1.0f : 30000.0f;
		C->LODDistanceFactor = bShowcaseQ ? 1.0f : 2.0f;
		const bool bTurn = (MirrorTick % FMath::Max(1, MirrorCaptures.Num())) == mi;
		const bool bNow = bInside ? (bShowcaseQ || bTurn) : ((MirrorTick % 10) == 0 && bTurn);
		if (bNow) C->CaptureScene();
	}
	for (UCanvasRenderTarget2D* RT : ReadoutRTs) if (RT && bInside) RT->UpdateResource();
}

static void DrawSegText(UCanvas* Canvas, const FString& Txt, int32 W, int32 H, const FLinearColor& Col)
{
	// segments a..g for 0-9, N, R
	auto Mask = [](TCHAR c) -> int32
	{
		switch (c)
		{
		case '0': return 0x3F; case '1': return 0x06; case '2': return 0x5B; case '3': return 0x4F; case '4': return 0x66;
		case '5': return 0x6D; case '6': return 0x7D; case '7': return 0x07; case '8': return 0x7F; case '9': return 0x6F;
		case 'N': return 0x54; case 'R': return 0x50; default: return 0;
		}
	};
	Canvas->K2_DrawTexture(nullptr, FVector2D::ZeroVector, FVector2D(W, H), FVector2D::ZeroVector, FVector2D::UnitVector, FLinearColor(0.004f, 0.005f, 0.008f), BLEND_Opaque);
	const int32 N = Txt.Len();
	const float Ch = H * 0.70f, Cw = Ch * 0.52f, Gap = Cw * 0.35f, T = FMath::Max(2.0f, Ch * 0.11f);
	float X = 0.5f * (W - (N * Cw + (N - 1) * Gap));
	const float Y = 0.5f * (H - Ch);
	for (int32 i = 0; i < N; ++i, X += Cw + Gap)
	{
		const int32 M = Mask(Txt[i]);
		const FVector2D P0(X, Y), P1(X + Cw, Y), P2(X, Y + Ch * 0.5f), P3(X + Cw, Y + Ch * 0.5f), P4(X, Y + Ch), P5(X + Cw, Y + Ch);
		const FVector2D Seg[7][2] = { {P0, P1}, {P1, P3}, {P3, P5}, {P4, P5}, {P2, P4}, {P0, P2}, {P2, P3} };
		const float Slant = 0.12f; // italic lean
		for (int32 k = 0; k < 7; ++k)
		{
			if (!(M & (1 << k))) continue;
			FVector2D A = Seg[k][0], B = Seg[k][1];
			const FVector2D D = (B - A).GetSafeNormal() * (T * 0.75f); // gap at both ends
			A += D; B -= D;
			A.X += (Y + Ch - A.Y) * Slant; B.X += (Y + Ch - B.Y) * Slant;
			Canvas->K2_DrawLine(A, B, T, Col);
		}
	}
}

[[maybe_unused]] static void DrawCentredText(UCanvas* Canvas, const FString& Txt, int32 W, int32 H, const FLinearColor& Col)
{
	UFont* Font = GEngine ? GEngine->GetLargeFont() : nullptr;
	if (!Font) return;
	Canvas->K2_DrawTexture(nullptr, FVector2D::ZeroVector, FVector2D(W, H), FVector2D::ZeroVector, FVector2D::UnitVector, FLinearColor(0.004f, 0.005f, 0.008f), BLEND_Opaque);
	const float Scale = 0.75f * H / FMath::Max(1.0f, (float)Font->GetMaxCharHeight());
	Canvas->K2_DrawText(Font, Txt, FVector2D(W * 0.5f, H * 0.5f), FVector2D(Scale, Scale), Col, 0.0f, FLinearColor::Transparent, FVector2D::ZeroVector, true, true);
}

void ANZChaosVehiclePawn::DrawReadoutSpeed(UCanvas* Canvas, int32 Width, int32 Height)
{
	if (Canvas) DrawSegText(Canvas, FString::FromInt(FMath::RoundToInt(GetSpeedKph())), Width, Height, FLinearColor(1.2f, 1.25f, 1.3f));
}

void ANZChaosVehiclePawn::DrawReadoutGear(UCanvas* Canvas, int32 Width, int32 Height)
{
	const int32 G = GetCurrentGear();
	if (Canvas) DrawSegText(Canvas, G < 0 ? TEXT("R") : (G == 0 ? TEXT("N") : FString::FromInt(G)), Width, Height, FLinearColor(1.3f, 0.9f, 0.2f));
}

void ANZChaosVehiclePawn::SetupLiveCluster()
{
	const FNZCarSpec& Spec = GetActiveCarSpec();
	UMaterialInstanceDynamic* MID = GaugeMID.Get();
	if (!MID || !Spec.Cluster.bValid) return;
	UTexture* BG = nullptr;
	BG = MID->K2_GetTextureParameterValue(TEXT("BaseTex"));
	if (BG && !BG->GetName().StartsWith(TEXT("CanvasRenderTarget"))) ClusterBackground = BG;
	if (!ClusterRT)
	{
		ClusterRT = UCanvasRenderTarget2D::CreateCanvasRenderTarget2D(this, UCanvasRenderTarget2D::StaticClass(), 2048, FMath::RoundToInt(2048.0f / FMath::Max(Spec.Cluster.Aspect, 1.0f)));
		if (!ClusterRT) return;
		ClusterRT->OnCanvasRenderTargetUpdate.AddDynamic(this, &ANZChaosVehiclePawn::DrawCluster);
	}
	MID->SetTextureParameterValue(TEXT("BaseTex"), ClusterRT);
	MID->SetTextureParameterValue(TEXT("EmissiveTex"), ClusterRT);
	ClusterRT->UpdateResource();
}

void ANZChaosVehiclePawn::DrawCluster(UCanvas* Canvas, int32 Width, int32 Height)
{
	if (!Canvas) return;
	const FNZClusterLayout& K = GetActiveCarSpec().Cluster;
	if (ClusterBackground)
	{
		Canvas->K2_DrawTexture(ClusterBackground, FVector2D::ZeroVector, FVector2D(Width, Height), FVector2D::ZeroVector, FVector2D::UnitVector, FLinearColor::White, BLEND_Opaque);
	}
	const float Rpm = GetEngineRPM();
	const float Kph = GetSpeedKph();
	for (const FNZClusterDial& D : K.Dials)
	{
		const float Val = D.Kind == TEXT("speed") ? Kph : Rpm;
		const float Frac = FMath::Clamp(Val / FMath::Max(D.Max, 1.0f), 0.0f, 1.0f);
		const FVector2D C(D.C.X * Width, D.C.Y * Height);
		if (D.Segments > 0)
		{
			const int32 Lit = FMath::RoundToInt(Frac * (D.Segments - 1));
			for (int32 i = 0; i <= Lit; ++i)
			{
				const float Fr = (float)i / (D.Segments - 1);
				const float Ang = FMath::DegreesToRadians(D.A0 + Fr * (D.A1 - D.A0));
				const FVector2D Dir(FMath::Cos(Ang), FMath::Sin(Ang));
				const bool bRed = D.Red > 0.f && Fr * D.Max >= D.Red;
				Canvas->K2_DrawLine(C + Dir * (D.R0 * Height), C + Dir * (D.R1 * Height), Height * 0.012f, bRed ? D.RedColor : D.Color);
			}
		}
		else
		{
			const float Ang = FMath::DegreesToRadians(D.A0 + Frac * (D.A1 - D.A0));
			const FVector2D Dir(FMath::Cos(Ang), FMath::Sin(Ang));
			const float R = D.R * Height;
			Canvas->K2_DrawLine(C - Dir * (R * 0.15f), C + Dir * (R * 0.86f), R * 0.045f, D.Color);
			Canvas->K2_DrawLine(C - Dir * (R * 0.15f), C + Dir * (R * 0.80f), R * 0.018f, FLinearColor(1.0f, 0.55f, 0.45f)); // needle highlight
			for (int32 k = 0; k < 16; ++k) // hub cap with a lit rim
			{
				const float A = k * PI / 16.0f;
				const FVector2D Q(FMath::Cos(A), FMath::Sin(A));
				Canvas->K2_DrawLine(C - Q * (R * 0.11f), C + Q * (R * 0.11f), R * 0.03f, FLinearColor(0.35f, 0.36f, 0.38f));
				Canvas->K2_DrawLine(C - Q * (R * 0.085f), C + Q * (R * 0.085f), R * 0.03f, FLinearColor(0.015f, 0.015f, 0.018f));
			}
		}
	}
	UFont* Font = GEngine ? GEngine->GetLargeFont() : nullptr;
	if (Font)
	{
		const float FontPx = FMath::Max(1.0f, (float)Font->GetMaxCharHeight());
		if (K.SpeedText.X >= 0.0f)
		{
			const float Scale = K.SpeedText.Z * Height / FontPx;
			Canvas->K2_DrawText(Font, FString::Printf(TEXT("%d"), FMath::RoundToInt(Kph)), FVector2D(K.SpeedText.X * Width, K.SpeedText.Y * Height),
				FVector2D(Scale, Scale), FLinearColor(0.93f, 0.94f, 0.96f), 0.0f, FLinearColor::Transparent, FVector2D::ZeroVector, true, true);
		}
		if (K.GearText.X >= 0.0f)
		{
			const int32 G = GetCurrentGear();
			const FString GS = G < 0 ? TEXT("R") : (G == 0 ? TEXT("N") : FString::FromInt(G));
			const float Scale = K.GearText.Z * Height / FontPx;
			Canvas->K2_DrawText(Font, GS, FVector2D(K.GearText.X * Width, K.GearText.Y * Height), FVector2D(Scale, Scale), K.GearColor,
				0.0f, FLinearColor::Transparent, FVector2D::ZeroVector, true, true);
		}
	}
}

bool ANZChaosVehiclePawn::GetWaterSurfaceZ(const FVector& Loc, float& OutZ)
{
	// THE single place that knows water levels. Interim constants (v54 lake planes) until the geography agent's
	// water-surface query (lakes from LiDAR: Wakatipu 309.35 m, Hayes 327.45 m; sloping rivers) replaces this body.
	const bool bInLakeHayes = (FMath::Abs(Loc.X - 305000.0f) < 120000.0f && FMath::Abs(Loc.Y - (-110000.0f)) < 190000.0f);
	if (bInLakeHayes && Loc.Z < 33080.0f) { OutZ = 33000.0f; return true; }
	if (Loc.Z < 31130.0f) { OutZ = 31050.0f; return true; }
	return false;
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
	if (UStaticMesh* BMesh = LoadObject<UStaticMesh>(nullptr, *Spec.BodyMesh))
	{
		BodyVisualMesh->SetStaticMesh(BMesh);
		BodyVisualMesh->EmptyOverrideMaterials();
	}
	for (int32 i = 0; i < 4; ++i)
	{
		WheelBaseLocations[i] = Spec.Hub(i);
		WheelRadiusCm[i] = Spec.Radius(i);
		if (UStaticMeshComponent* W = WheelComp(i))
		{
			W->SetStaticMesh(Spec.WheelMeshes.IsValidIndex(i) ? LoadObject<UStaticMesh>(nullptr, *Spec.WheelMeshes[i]) : nullptr);
			W->SetRelativeLocation(WheelBaseLocations[i]);
		}
		if (UStaticMeshComponent* C = CaliperComp(i))
		{
			const bool bHas = Spec.CaliperMeshes.IsValidIndex(i) && !Spec.CaliperMeshes[i].IsEmpty();
			C->SetStaticMesh(bHas ? LoadObject<UStaticMesh>(nullptr, *Spec.CaliperMeshes[i]) : nullptr);
			C->SetVisibility(bHas);
			C->SetRelativeLocation(WheelBaseLocations[i]);
		}
	}

	// Driver: per-car mesh if the car data names one, else the shared seated driver positioned on the car's seat.
	// The shared mesh was authored in the 458's body space around seat (-12, -34.6, 36).
	UStaticMesh* DMesh = nullptr;
	if (!Spec.DriverMesh.IsEmpty()) DMesh = LoadObject<UStaticMesh>(nullptr, *Spec.DriverMesh);
	if (!DMesh) DMesh = LoadObject<UStaticMesh>(nullptr, TEXT("/Game/Vehicles/Ferrari458/SM_NZ_Driver.SM_NZ_Driver"));
	const bool bOwnDriver = (DMesh && !Spec.DriverMesh.IsEmpty() && DMesh->GetPathName().Contains(TEXT("/Drivers/")));
	DriverVisualMesh->SetStaticMesh(DMesh);
	DriverVisualMesh->SetRelativeLocation(bOwnDriver ? Spec.DriverSeatCm : (Spec.DriverSeatCm - FVector(-12.0f, -34.6f, 36.0f)));
	UStaticMesh* FPMesh = Spec.DriverFPMesh.IsEmpty() ? nullptr : LoadObject<UStaticMesh>(nullptr, *Spec.DriverFPMesh);
	DriverFPVisualMesh->SetStaticMesh(FPMesh);
	DriverFPVisualMesh->SetRelativeLocation(Spec.DriverSeatCm);

	// Lamps at the car's own lamp units
	const FVector HL = Spec.HeadLampsCm.Num() > 0 ? Spec.HeadLampsCm[0] : FVector(Spec.BodyMaxCm.X - 30.0f, -65.0f, 62.0f);
	const FVector HR = Spec.HeadLampsCm.Num() > 1 ? Spec.HeadLampsCm[1] : FVector(HL.X, -HL.Y, HL.Z);
	const FVector Ahead(14.0f, 0.0f, 0.0f); // just in front of the lens so the lamp geometry never blocks it
	LeftHeadlight->SetRelativeLocation(HL + Ahead);
	RightHeadlight->SetRelativeLocation(HR + Ahead);
	LeftHeadlightSpread->SetRelativeLocation(HL + Ahead);
	RightHeadlightSpread->SetRelativeLocation(HR + Ahead);
	const FVector TL = Spec.TailLampsCm.Num() > 0 ? Spec.TailLampsCm[0] : FVector(Spec.BodyMinCm.X + 20.0f, -64.0f, 80.0f);
	const FVector TR = Spec.TailLampsCm.Num() > 1 ? Spec.TailLampsCm[1] : FVector(TL.X, -TL.Y, TL.Z);
	LeftBrakeLight->SetRelativeLocation(TL - FVector(18.0f, 0.0f, 0.0f));
	RightBrakeLight->SetRelativeLocation(TR - FVector(18.0f, 0.0f, 0.0f));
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
	GaugeMID.Reset();
	BuildLampMaterialList();
	SetupLiveCluster();
	SetupLiveInstruments(Spec);
	UpdateLampState(true);
	bBodyZInit = false;

	UE_LOG(LogTemp, Display, TEXT("[NZChaosVehiclePawn] Car %d/%d: %s (%s)"), ActiveCarIndex + 1, All.Num(), *Spec.DisplayName(), *Spec.Id);
	if (ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this)))
	{
		GM->PushBanner(
			Spec.DisplayName(),
			FString::Printf(TEXT("%s  |  PI %d  |  %.0f HP  |  %s"),
				*Spec.Category, Spec.PIRating, Spec.Horsepower,
				Spec.Drivetrain == ENZDrivetrain::AWD ? TEXT("AWD") : Spec.Drivetrain == ENZDrivetrain::FWD ? TEXT("FWD") : TEXT("RWD"))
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
	UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent());
	USkeletalMeshComponent* Skel = GetMesh();
	if (!Move || !Skel) return;

	Move->Mass = Spec.MassKg;
	Move->DragCoefficient = Spec.DragCoefficient;
	Move->ChassisWidth = FMath::Max(150.0f, Spec.BodyMaxCm.Y - Spec.BodyMinCm.Y);
	Move->ChassisHeight = FMath::Max(100.0f, Spec.BodyMaxCm.Z - Spec.BodyMinCm.Z);

	// Torque curve shaped around the car's peak torque; Chaos drivetrain losses compensated as in v54.
	const float PeakT = Spec.PeakTorqueNm * 1.3f;
	Move->EngineSetup.MaxTorque = PeakT;
	Move->EngineSetup.MaxRPM = Spec.RedlineRPM;
	Move->EngineSetup.EngineIdleRPM = Spec.IdleRPM;
	FRichCurve* Curve = Move->EngineSetup.TorqueCurve.GetRichCurve();
	Curve->Reset();
	Curve->AddKey(Spec.IdleRPM * 0.9f, 0.72f);
	Curve->AddKey(Spec.RedlineRPM * 0.30f, 0.90f);
	Curve->AddKey(Spec.RedlineRPM * 0.65f, 1.00f);
	Curve->AddKey(Spec.RedlineRPM * 0.90f, 0.94f);
	Curve->AddKey(Spec.RedlineRPM, 0.80f);

	if (Spec.GearRatios.Num() > 0)
	{
		Move->TransmissionSetup.ForwardGearRatios = Spec.GearRatios;
		Move->TransmissionSetup.FinalRatio = Spec.FinalDrive;
	}
	else
	{
		Move->TransmissionSetup.ForwardGearRatios = { 3.15f, 2.22f, 1.65f, 1.28f, 1.02f, 0.82f };
		Move->TransmissionSetup.FinalRatio = 3.6f;
	}
	Move->TransmissionSetup.ReverseGearRatios = { 3.40f };
	Move->TransmissionSetup.ChangeUpRPM = Spec.RedlineRPM * 0.92f;
	Move->TransmissionSetup.ChangeDownRPM = Spec.RedlineRPM * 0.45f;

	Move->DifferentialSetup.DifferentialType = (Spec.Drivetrain == ENZDrivetrain::AWD) ? EVehicleDifferential::AllWheelDrive
		: (Spec.Drivetrain == ENZDrivetrain::FWD) ? EVehicleDifferential::FrontWheelDrive : EVehicleDifferential::RearWheelDrive;
	// Chaos: FrontRearSplit < 0.5 sends more torque to the front axle
	Move->DifferentialSetup.FrontRearSplit = FMath::Clamp(1.0f - Spec.FrontTorqueRatio, 0.0f, 1.0f);

	// Put the physics wheels where this car's wheels are (wheelbase and track from the model), keeping the rig's axle
	// height; remember the rest axle height for the visuals.
	for (int32 i = 0; i < 4 && i < Move->WheelSetups.Num(); ++i)
	{
		const FVector Bone = Skel->GetBoneIndex(WheelBoneNames[i]) != INDEX_NONE
			? Skel->GetBoneLocation(WheelBoneNames[i], EBoneSpaces::ComponentSpace) : FVector(WheelBaseLocations[i].X, WheelBaseLocations[i].Y, 32.0f);
		const FVector Want = Spec.Hub(i);
		Move->WheelSetups[i].AdditionalOffset = FVector(Want.X - Bone.X, Want.Y - Bone.Y, 0.0f);
		PhysAxleZ[i] = Bone.Z;
	}
	Move->bMechanicalSimEnabled = true;
	Move->RecreatePhysicsState();
	for (int32 i = 0; i < 4; ++i)
	{
		Move->SetWheelRadius(i, Spec.Radius(i));
		if (i < 2) Move->SetWheelMaxSteerAngle(i, Spec.MaxSteerDeg);
	}

	if (UPrimitiveComponent* RootPrim = Cast<UPrimitiveComponent>(GetRootComponent()))
	{
		const float CoMX = Spec.EnginePosition.Equals(TEXT("rear"), ESearchCase::IgnoreCase) ? -22.0f
			: Spec.EnginePosition.Equals(TEXT("mid"), ESearchCase::IgnoreCase) ? -8.0f : 10.0f;
		RootPrim->SetCenterOfMass(FVector(CoMX, 0.0f, -34.0f));
	}
}

void ANZChaosVehiclePawn::ApplyCarPaintMaterial(const FNZCarSpec& Spec)
{
	if (Spec.Paints.Num() == 0 || !BodyVisualMesh) return;
	const FNZPaintOption& Opt = Spec.Paints[ActivePaintIndex % Spec.Paints.Num()];
	float Metal = 0.0f, Rough = 0.25f; // NZ_PATCH_P3
	if (Opt.Finish.Equals(TEXT("metallic"), ESearchCase::IgnoreCase)) { Metal = 0.55f; Rough = 0.36f; }
	else if (Opt.Finish.Equals(TEXT("pearl"), ESearchCase::IgnoreCase)) { Metal = 0.35f; Rough = 0.33f; }
	else if (Opt.Finish.Equals(TEXT("matte"), ESearchCase::IgnoreCase)) { Metal = 0.0f; Rough = 0.7f; }

	PaintMIDs.Reset();
	const TArray<FName> Slots = BodyVisualMesh->GetMaterialSlotNames();
	for (int32 i = 0; i < Slots.Num(); ++i)
	{
		const FString SN = Slots[i].ToString();
		if (SN.Equals(TEXT("paint")) || SN.StartsWith(TEXT("paint__")))
		{
			if (UMaterialInstanceDynamic* MID = BodyVisualMesh->CreateAndSetMaterialInstanceDynamic(i))
			{
				MID->SetVectorParameterValue(TEXT("BaseColor"), Opt.Color);
				MID->SetScalarParameterValue(TEXT("Metallic"), Metal);
				MID->SetScalarParameterValue(TEXT("Roughness"), Rough);
				PaintMIDs.Add(MID);
			}
		}
	}
}

void ANZChaosVehiclePawn::BuildLampMaterialList()
{
	LampSlots.Reset();
	if (!BodyVisualMesh) return;
	const TArray<FName> Slots = BodyVisualMesh->GetMaterialSlotNames();
	for (int32 i = 0; i < Slots.Num(); ++i)
	{
		FString SN = Slots[i].ToString();
		int32 Sep = INDEX_NONE;
		if (SN.FindChar(TEXT('_'), Sep) && SN.Contains(TEXT("__")))
		{
			SN = SN.Left(SN.Find(TEXT("__")));
		}
		if (SN.StartsWith(TEXT("lamp_")) || SN.Equals(TEXT("gauge")))
		{
			if (UMaterialInstanceDynamic* MID = BodyVisualMesh->CreateAndSetMaterialInstanceDynamic(i))
			{
				FLampSlot L;
				L.MID = MID;
				L.Role = FName(*SN);
				LampSlots.Add(L);
				if (SN.Equals(TEXT("gauge"))) GaugeMID = MID;
			}
		}
	}
	LastLampKey = -1.0f;
}

void ANZChaosVehiclePawn::UpdateLampState(bool bForce)
{
	// One deterministic rule set for every capture: in daylight with no brake input, every lamp is OFF.
	const bool bBraking = RawBrakeInput > 0.05f;
	const bool bReverse = GetCurrentGear() < 0;
	const float Key = (bBraking ? 1.f : 0.f) + (bHeadlightsOn ? 2.f : 0.f) + (bReverse ? 4.f : 0.f);
	if (!bForce && Key == LastLampKey) return;
	LastLampKey = Key;

	for (const FLampSlot& L : LampSlots)
	{
		UMaterialInstanceDynamic* MID = L.MID.Get();
		if (!MID) continue;
		float I = 0.0f;
		if (L.Role == FName("lamp_tail")) I = FMath::Max(bHeadlightsOn ? 0.16f : 0.0f, bBraking ? 1.0f : 0.0f);
		else if (L.Role == FName("lamp_head")) I = bHeadlightsOn ? 1.0f : 0.0f;
		else if (L.Role == FName("lamp_reverse")) I = bReverse ? 1.0f : 0.0f;
		else if (L.Role == FName("gauge")) I = bHeadlightsOn ? 0.35f : 0.0f;
		MID->SetScalarParameterValue(TEXT("LampIntensity"), I);
	}
	const float BrakeI = bBraking ? 900.0f : 0.0f;
	for (UPointLightComponent* BL : { LeftBrakeLight.Get(), RightBrakeLight.Get() })
	{
		if (!BL) continue;
		BL->SetIntensity(BrakeI);
		BL->SetVisibility(bBraking);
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
		if (DriverVisualMesh) DriverVisualMesh->SetVisibility(true);
		return;
	}
	const FNZCarSpec& Spec = GetActiveCarSpec();
	const float LenScale = FMath::Clamp((Spec.BodyMaxCm.X - Spec.BodyMinCm.X) / 453.0f, 0.8f, 1.3f);
	const float SpeedAlpha = FMath::Clamp(GetSpeedKph() / 300.0f, 0.0f, 1.0f);
	const float CornerYaw = (CameraMode <= 1) ? (SmoothedSteerInput * 6.5f * FMath::Clamp(GetSpeedKph() / 60.0f, 0.0f, 1.0f)) : 0.0f;
	const float AccelPull = RawThrottleInput * SpeedAlpha * 42.0f;
	float TargetArm = 540.0f * LenScale + AccelPull;
	FVector TargetLoc(0.0f, 0.0f, 118.0f);
	FRotator TargetRot(-6.2f, CornerYaw, 0.0f);
	float TargetFOV = 78.0f + SpeedAlpha * 14.0f;
	const FVector BodyOff(0.0f, 0.0f, BodyZ);

	switch (CameraMode)
	{
	case 0: // Chase far
		break;
	case 1: // Chase close
		TargetArm = 415.0f * LenScale + AccelPull * 0.6f;
		TargetLoc = FVector(0.0f, 0.0f, 108.0f);
		TargetRot = FRotator(-5.2f, CornerYaw * 0.7f, 0.0f);
		TargetFOV += 3.0f;
		break;
	case 2: // Bonnet
		TargetArm = 0.0f;
		TargetLoc = FVector(Spec.CockpitEyeCm.X + 45.0f, 0.0f, Spec.CockpitEyeCm.Z + 12.0f) + BodyOff;
		TargetRot = FRotator(-2.0f, 0.0f, 0.0f);
		TargetFOV += 5.0f;
		break;
	case 3: // Low rear three-quarter
		TargetArm = 490.0f * LenScale;
		TargetLoc = FVector(25.0f, 0.0f, 96.0f);
		TargetRot = FRotator(-5.0f, -28.0f, 0.0f);
		TargetFOV = 64.0f;
		break;
	case 4: // Cockpit, driver's eye
		TargetArm = 0.0f;
		TargetLoc = Spec.CockpitEyeCm + FVector(-2.0f, 0.0f, 6.0f) + BodyOff;
		TargetRot = FRotator(-11.0f, 0.0f, 0.0f);
		TargetFOV = 62.0f; // horizontal, as the reference games' cockpit cameras
		break;
	case 5: // Front three-quarter, from the sunlit side, whole car with ground and sky
	case 6: // Side profile, sunlit side
	{
		bool bRightLitB = true;
		TActorIterator<ADirectionalLight> SunB(GetWorld());
		if (SunB) bRightLitB = FVector::DotProduct(-SunB->GetActorForwardVector(), GetActorRightVector()) >= 0.0f;
		const float Side = bRightLitB ? -1.0f : 1.0f; // spring-arm yaw sign that puts the camera on the lit side
		if (CameraMode == 5)
		{
			TargetArm = 640.0f * LenScale;
			TargetLoc = FVector(15.0f, 0.0f, 80.0f);
			TargetRot = FRotator(-6.0f, Side * 146.0f, 0.0f);
			TargetFOV = 50.0f;
		}
		else
		{
			TargetArm = 620.0f * LenScale;
			TargetLoc = FVector(0.0f, 0.0f, 80.0f);
			TargetRot = FRotator(-3.0f, Side * 90.0f, 0.0f);
			TargetFOV = 50.0f;
		}
		break;
	}
	default: // Front wheel close-up, on whichever side the sun lights
	{
		bool bRightLit = true;
		TActorIterator<ADirectionalLight> SunIt(GetWorld());
		if (SunIt)
		{
			const FVector ToSun = -SunIt->GetActorForwardVector();
			bRightLit = FVector::DotProduct(ToSun, GetActorRightVector()) >= 0.0f;
		}
		const FVector Hub = Spec.Hub(bRightLit ? 1 : 0);
		TargetArm = 135.0f;
		TargetLoc = FVector(Hub.X, Hub.Y, Hub.Z + 2.0f) + BodyOff;
		TargetRot = FRotator(-3.5f, bRightLit ? -90.0f : 90.0f, 0.0f);
		TargetFOV = 46.0f;
		break;
	}
	}

	if (DriverVisualMesh)
	{
		const bool bFirstPerson = (CameraMode == 4) && DriverFPVisualMesh && DriverFPVisualMesh->GetStaticMesh();
		DriverVisualMesh->SetVisibility(CameraMode != 2 && CameraMode != 4);
		if (DriverFPVisualMesh) DriverFPVisualMesh->SetVisibility(bFirstPerson);
	}

	// Inside the cabin the meter sees mostly dark trim: bias exposure up a little so the road and dash both read.
	ChaseCamera->PostProcessSettings.bOverride_AutoExposureBias = (CameraMode == 4);
	ChaseCamera->PostProcessSettings.AutoExposureBias = (CameraMode == 4) ? 1.0f : 0.0f;
	SpringArm->TargetArmLength = FMath::FInterpTo(SpringArm->TargetArmLength, TargetArm, DeltaSeconds, 6.5f);
	SpringArm->SetRelativeLocation(FMath::VInterpTo(SpringArm->GetRelativeLocation(), TargetLoc, DeltaSeconds, 6.5f));
	SpringArm->SetRelativeRotation(FMath::RInterpTo(SpringArm->GetRelativeRotation(), TargetRot, DeltaSeconds, 6.0f));
	ChaseCamera->SetFieldOfView(FMath::FInterpTo(ChaseCamera->FieldOfView, TargetFOV, DeltaSeconds, 5.5f));
}

void ANZChaosVehiclePawn::ToggleHeadlights()
{
	SetHeadlights(!bHeadlightsOn);
}

void ANZChaosVehiclePawn::SetHeadlights(bool bOn)
{
	bHeadlightsOn = bOn;
	// Candela values tuned against the QLDC streetlights (95000 unitless ~ 150 cd) so the beam reads on the road
	// 10-40 m ahead at dusk; hot spot aimed 1.6 deg down, spread beam lights the near road and verges.
	for (USpotLightComponent* L : { LeftHeadlight.Get(), RightHeadlight.Get() })
	{
		if (!L) continue;
		L->SetIntensity(bOn ? 15000.0f : 0.0f);
		L->SetLightColor(FLinearColor(1.0f, 0.90f, 0.76f)); // warm white
		L->SetVisibility(bOn);
	}
	// The IES beam carries its own fill; the old spread spots are only a fallback if the profile is missing.
	for (USpotLightComponent* L : { LeftHeadlightSpread.Get(), RightHeadlightSpread.Get() })
	{
		if (!L) continue;
		L->SetIntensity((bOn && !bHeadlampIES) ? 2000.0f : 0.0f);
		L->SetVisibility(bOn && !bHeadlampIES);
	}
	UpdateLampState(true);
}

void ANZChaosVehiclePawn::SetBeamFlip(float FlipU, float FlipV)
{
	BeamFlipU = FlipU;
	BeamFlipV = FlipV;
	ApplyHeadlampPattern();
}

void ANZChaosVehiclePawn::ApplyHeadlampPattern()
{
	// Low beam from a photometric (IES) profile: soft cut-off just under the horizon, hot spot below it reaching
	// ~50 m, kick-up towards the left kerb (left-hand traffic), dim wide fill for the near road. One spot per lamp.
	static const int32 Variants[4] = { 0, 90, 180, 270 };
	const int32 Idx = FMath::Clamp(FMath::RoundToInt(BeamFlipU) + 2 * FMath::RoundToInt(BeamFlipV), 0, 3);
	const FString Path = FString::Printf(TEXT("/Game/Vehicles/Shared/Textures/IES_NZCar_LowBeam_%d.IES_NZCar_LowBeam_%d"), Variants[Idx], Variants[Idx]);
	UTextureLightProfile* Profile = LoadObject<UTextureLightProfile>(nullptr, *Path);
	if (!Profile)
	{
		UE_LOG(LogTemp, Warning, TEXT("[NZChaosVehiclePawn] headlamp IES profile missing: %s"), *Path);
		return;
	}
	for (USpotLightComponent* L : { LeftHeadlight.Get(), RightHeadlight.Get() })
	{
		if (!L) continue;
		L->SetLightFunctionMaterial(nullptr);
		L->SetIESTexture(Profile);
		L->SetUseIESBrightness(false);
		L->SetInnerConeAngle(55.0f);
		L->SetOuterConeAngle(70.0f);
		L->SetRelativeRotation(FRotator(-1.0f, 0.0f, 0.0f));
	}
	bHeadlampIES = true;
}

void ANZChaosVehiclePawn::ResetToRoad()
{
	TeleportToLocation(LastSafeLocation + FVector(0, 0, 80.0f), LastSafeRotation.Yaw);
}

void ANZChaosVehiclePawn::TeleportToLocation(FVector LocationCm, float YawDeg)
{
	TeleportRolling(LocationCm, YawDeg, 0.0f);
}

void ANZChaosVehiclePawn::TeleportRolling(FVector LocationCm, float YawDeg, float SpeedKph)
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
		const float YawRad = FMath::DegreesToRadians(YawDeg);
		RootPrim->SetPhysicsLinearVelocity(FVector(FMath::Cos(YawRad), FMath::Sin(YawRad), 0.0f) * (SpeedKph / 0.036f));
		RootPrim->SetPhysicsAngularVelocityInDegrees(FVector::ZeroVector);
	}
	SmoothedSteerInput = 0.0f;
	RawSteerInput = 0.0f;
	bBodyZInit = false;
}

float ANZChaosVehiclePawn::GetSpeedKph() const
{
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

int32 ANZChaosVehiclePawn::GetWheelsOnGround() const
{
	int32 N = 0;
	if (const UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		for (const UChaosVehicleWheel* W : Move->Wheels)
		{
			if (W && W->IsInAir() == false) ++N;
		}
	}
	return N;
}

float ANZChaosVehiclePawn::GetFrontSteerAngleDeg() const
{
	if (const UChaosWheeledVehicleMovementComponent* Move = Cast<UChaosWheeledVehicleMovementComponent>(GetVehicleMovementComponent()))
	{
		if (Move->Wheels.Num() >= 2 && Move->Wheels[0] && Move->Wheels[1])
		{
			return 0.5f * (Move->Wheels[0]->GetSteerAngle() + Move->Wheels[1]->GetSteerAngle());
		}
	}
	return 0.0f;
}

float ANZChaosVehiclePawn::GetWheelbaseCm() const
{
	const FNZCarSpec& S = GetActiveCarSpec();
	return FMath::Max(150.0f, S.Hub(0).X - S.Hub(2).X);
}

const FNZCarSpec& ANZChaosVehiclePawn::GetActiveCarSpec() const
{
	const TArray<FNZCarSpec>& All = FNZCarCatalog::GetAllCars();
	return All[FMath::Clamp(ActiveCarIndex, 0, All.Num() - 1)];
}
