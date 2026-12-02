#pragma once

#include "CoreMinimal.h"
#include "WheeledVehiclePawn.h"
#include "Vehicles/NZVehicleData.h"
#include "NZChaosVehiclePawn.generated.h"

class USpringArmComponent;
class UCameraComponent;
class USpotLightComponent;
class UPointLightComponent;
class UStaticMeshComponent;
class UMaterialInstanceDynamic;
class UNZVehicleAudioComponent;

UCLASS()
class NZDRIVE_API ANZChaosVehiclePawn : public AWheeledVehiclePawn
{
	GENERATED_BODY()

public:
	ANZChaosVehiclePawn();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;
	virtual void SetupPlayerInputComponent(UInputComponent* PlayerInputComponent) override;

	UFUNCTION(BlueprintCallable, Category="NZDrive|Garage")
	void SelectCarByIndex(int32 NewIndex);

	UFUNCTION(BlueprintCallable, Category="NZDrive|Garage")
	void CycleNextCar();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Garage")
	void CyclePrevCar();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Garage")
	void CycleFactoryPaint();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Camera")
	void CycleCameraMode();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Camera")
	void SetFreeCamera(FVector WorldLoc, FRotator WorldRot, float FovDeg = 58.0f);

	UFUNCTION(BlueprintCallable, Category="NZDrive|Camera")
	void ClearFreeCamera();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Vehicle")
	void SnapCameraInstant();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Vehicle")
	void ToggleHeadlights();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Vehicle")
	void ResetToRoad();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Vehicle")
	void TeleportToLocation(FVector LocationCm, float YawDeg);

	// Telemetry getters for Horizon HUD & Skill Chain subsystem
	UFUNCTION(BlueprintPure, Category="NZDrive|Telemetry")
	float GetSpeedKph() const;

	UFUNCTION(BlueprintPure, Category="NZDrive|Telemetry")
	float GetEngineRPM() const;

	UFUNCTION(BlueprintPure, Category="NZDrive|Telemetry")
	int32 GetCurrentGear() const;

	UFUNCTION(BlueprintPure, Category="NZDrive|Telemetry")
	float GetSlipAngleDeg() const { return SlipAngleDeg; }

	UFUNCTION(BlueprintPure, Category="NZDrive|Telemetry")
	bool IsAirborne() const { return AirborneSeconds > 0.15f; }

	UFUNCTION(BlueprintPure, Category="NZDrive|Telemetry")
	float GetWaterDepthCm() const { return WaterDepthCm; }

	UFUNCTION(BlueprintPure, Category="NZDrive|Telemetry")
	bool IsInWater() const { return bInWater; }

	UFUNCTION(BlueprintCallable, Category="NZDrive|Test")
	void SetAutomatedControls(float Throttle, float Brake, float Steer, bool bHandbrake);

	UFUNCTION(BlueprintPure, Category="NZDrive|Garage")
	const FNZCarSpec& GetActiveCarSpec() const;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Camera")
	TObjectPtr<USpringArmComponent> SpringArm;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Camera")
	TObjectPtr<UCameraComponent> ChaseCamera;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> BodyVisualMesh;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> DriverVisualMesh;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> GlassVisualMesh;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> WheelMeshFL;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> WheelMeshFR;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> WheelMeshBL;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> WheelMeshBR;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Lighting")
	TObjectPtr<USpotLightComponent> LeftHeadlight;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Lighting")
	TObjectPtr<USpotLightComponent> RightHeadlight;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Lighting")
	TObjectPtr<UPointLightComponent> LeftBrakeLight;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Lighting")
	TObjectPtr<UPointLightComponent> RightBrakeLight;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Audio")
	TObjectPtr<UNZVehicleAudioComponent> EngineAudio;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Garage")
	int32 ActiveCarIndex = 0;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Garage")
	int32 ActivePaintIndex = 0;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Camera")
	int32 CameraMode = 0; // 0=Chase Far, 1=Chase Close, 2=Hood, 3=3/4 Autovista

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Assists")
	bool bABSEnabled = true;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Assists")
	bool bTCSEnabled = true;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Lighting")
	bool bHeadlightsOn = false;

protected:
	void OnThrottle(float Value);
	void OnBrake(float Value);
	void OnSteer(float Value);
	void OnHandbrakePressed();
	void OnHandbrakeReleased();
	void OnToggleABS();
	void OnToggleTCS();
	void OnToggleGarage();
	void OnToggleFastTravel();
	void OnCycleTimeOfDay();
	void OnTogglePhotoMode();
	void OnToggleQualityPreset();

	void ApplyCarVisualMeshes(const FNZCarSpec& Spec);
	void ApplyCarPhysicsTuning(const FNZCarSpec& Spec);
	void ApplyCarPaintMaterial(const FNZCarSpec& Spec);
	void UpdateCameraForMode(float DeltaSeconds);

	bool bFreeCameraActive = false;
	FVector FreeCamWorldLoc = FVector::ZeroVector;
	FRotator FreeCamWorldRot = FRotator::ZeroRotator;
	float FreeCamFov = 58.0f;
	bool bActiveCarIsAventador = false;

	UPROPERTY()
	TObjectPtr<UMaterialInstanceDynamic> PaintMID;

	FVector WheelBaseLocations[4];
	float WheelSpinDeg[4] = { 0.0f, 0.0f, 0.0f, 0.0f };

	float SlipAngleDeg = 0.0f;
	float AirborneSeconds = 0.0f;
	float RawSteerInput = 0.0f;
	float SmoothedSteerInput = 0.0f;
	float RawThrottleInput = 0.0f;
	float RawBrakeInput = 0.0f;
	bool bHandbrakeHeld = false;
	float WaterSubmergedSeconds = 0.0f;
	float WaterDepthCm = 0.0f;
	bool bInWater = false;
	bool bAutomatedInputActive = false;
	FVector LastSafeLocation = FVector::ZeroVector;
	FRotator LastSafeRotation = FRotator::ZeroRotator;
};
