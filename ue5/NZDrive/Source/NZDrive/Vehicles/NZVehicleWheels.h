#pragma once

#include "CoreMinimal.h"
#include "ChaosVehicleWheel.h"
#include "NZVehicleWheels.generated.h"

UCLASS()
class NZDRIVE_API UNZWheelFront : public UChaosVehicleWheel
{
	GENERATED_BODY()
public:
	UNZWheelFront()
	{
		AxleType = EAxleType::Front;
		bAffectedBySteering = true;
		bAffectedByBrake = true;
		bAffectedByHandbrake = false;
		bAffectedByEngine = true;
		bABSEnabled = true;
		bTractionControlEnabled = false; // Handled smoothly by Forza yaw/slip assist without choking launch torque!
		MaxSteerAngle = 40.0f;
		WheelRadius = 35.0f;
		WheelWidth = 27.0f;
		FrictionForceMultiplier = 4.6f;
		CorneringStiffness = 2200.0f;
		SideSlipModifier = 1.0f;
		SlipThreshold = 24.0f;
		SkidThreshold = 24.0f;
		SuspensionMaxRaise = 7.0f;
		SuspensionMaxDrop = 9.0f;
		SpringRate = 780.0f;
		SpringPreload = 135.0f;
		SuspensionDampingRatio = 0.88f;
		RollbarScaling = 0.85f; // Flat, razor-sharp Ferrari supercar cornering!
		MaxBrakeTorque = 6800.0f;
		SweepType = ESweepType::ComplexSweep;
	}
};

UCLASS()
class NZDRIVE_API UNZWheelRear : public UChaosVehicleWheel
{
	GENERATED_BODY()
public:
	UNZWheelRear()
	{
		AxleType = EAxleType::Rear;
		bAffectedBySteering = false;
		bAffectedByBrake = true;
		bAffectedByHandbrake = true;
		bAffectedByEngine = true;
		bABSEnabled = true;
		bTractionControlEnabled = false;
		WheelRadius = 36.0f;
		WheelWidth = 31.0f;
		FrictionForceMultiplier = 4.9f;
		CorneringStiffness = 2350.0f;
		SideSlipModifier = 1.08f; // Planted Forza supercar rear grip; tap Handbrake for smooth controlled drifts!
		SlipThreshold = 24.0f;
		SkidThreshold = 24.0f;
		SuspensionMaxRaise = 7.0f;
		SuspensionMaxDrop = 9.0f;
		SpringRate = 820.0f;
		SpringPreload = 140.0f;
		SuspensionDampingRatio = 0.90f;
		RollbarScaling = 0.88f;
		MaxBrakeTorque = 5400.0f;
		MaxHandBrakeTorque = 8500.0f;
		SweepType = ESweepType::ComplexSweep;
	}
};
