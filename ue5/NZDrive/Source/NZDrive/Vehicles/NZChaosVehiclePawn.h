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
class UCanvasRenderTarget2D;
class UCanvas;
class UTexture;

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
	void SetHeadlights(bool bOn);

	/** Orientation of the low-beam light-function pattern in the spot cone (light-space axis convention). */
	UFUNCTION(BlueprintCallable, Category="NZDrive|Vehicle")
	void SetBeamFlip(float FlipU, float FlipV);

	UFUNCTION(BlueprintCallable, Category="NZDrive|Vehicle")
	void ResetToRoad();

	UFUNCTION(BlueprintCallable, Category="NZDrive|Vehicle")
	void TeleportToLocation(FVector LocationCm, float YawDeg);

	/** Teleport and launch already rolling along YawDeg at SpeedKph (rolling start for motion captures). */
	UFUNCTION(BlueprintCallable, Category="NZDrive|Vehicle")
	void TeleportRolling(FVector LocationCm, float YawDeg, float SpeedKph);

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

	/** Water surface height (cm) at this location, or false when there is no water there. Only place with levels. */
	static bool GetWaterSurfaceZ(const FVector& Loc, float& OutZ);

	/** Number of wheels whose suspension currently touches the ground. */
	UFUNCTION(BlueprintPure, Category="NZDrive|Telemetry")
	int32 GetWheelsOnGround() const;

	/** Current front-axle steer angle in degrees and the input that produced it (for the capture autopilot). */
	float GetFrontSteerAngleDeg() const;
	float GetSmoothedSteerInput() const { return SmoothedSteerInput; }
	float GetWheelbaseCm() const;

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

	/** First-person driver body (no head) shown in the cockpit view so the hands and forearms on the wheel are visible. */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> DriverFPVisualMesh;

	/** Live instrument cluster (speed, revs, gear) drawn into a canvas render target on the gauge material. */
	UPROPERTY(Transient)
	TObjectPtr<UCanvasRenderTarget2D> ClusterRT;

	UPROPERTY(Transient)
	TObjectPtr<UTexture> ClusterBackground;

	UFUNCTION()
	void DrawCluster(UCanvas* Canvas, int32 Width, int32 Height);

	UFUNCTION()
	void DrawReadoutSpeed(UCanvas* Canvas, int32 Width, int32 Height);

	UFUNCTION()
	void DrawReadoutGear(UCanvas* Canvas, int32 Width, int32 Height);

	/** Live instrument needles (one component per modelled needle). */
	UPROPERTY(Transient)
	TArray<TObjectPtr<UStaticMeshComponent>> NeedleComps;

	/** Rear-view captures feeding the live mirror glass. */
	UPROPERTY(Transient)
	TArray<TObjectPtr<class USceneCaptureComponent2D>> MirrorCaptures;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UCanvasRenderTarget2D>> ReadoutRTs;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> WheelMeshFL;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> WheelMeshFR;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> WheelMeshBL;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> WheelMeshBR;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> CaliperMeshFL;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> CaliperMeshFR;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> CaliperMeshBL;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Visuals")
	TObjectPtr<UStaticMeshComponent> CaliperMeshBR;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Lighting")
	TObjectPtr<USpotLightComponent> LeftHeadlight;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Lighting")
	TObjectPtr<USpotLightComponent> RightHeadlight;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Lighting")
	TObjectPtr<USpotLightComponent> LeftHeadlightSpread;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="Lighting")
	TObjectPtr<USpotLightComponent> RightHeadlightSpread;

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
	int32 CameraMode = 0; // 0=Chase Far, 1=Chase Close, 2=Hood, 3=3/4 Autovista, 4=Cockpit, 5=Front 3/4, 6=Side, 7=Wheel

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Assists")
	bool bABSEnabled = true;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Assists")
	bool bTCSEnabled = true;

	UPROPERTY(BlueprintReadOnly, Category="NZDrive|Lighting")
	bool bHeadlightsOn = false;

	/** Live mirror captures on/off (perf measurement; batch field "mirrors"). */
	UPROPERTY(BlueprintReadWrite, Category="NZDrive|Visuals")
	bool bMirrorsEnabled = true;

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
	void BuildLampMaterialList();
	void UpdateLampState(bool bForce);
	void UpdateCameraForMode(float DeltaSeconds);
	UStaticMeshComponent* WheelComp(int32 i) const;
	UStaticMeshComponent* CaliperComp(int32 i) const;

	bool bFreeCameraActive = false;
	FVector FreeCamWorldLoc = FVector::ZeroVector;
	FRotator FreeCamWorldRot = FRotator::ZeroRotator;
	float FreeCamFov = 58.0f;

	/** Lamp / paint material instances on the body, with their role parsed from the slot name. */
	struct FLampSlot
	{
		TWeakObjectPtr<UMaterialInstanceDynamic> MID;
		FName Role;
	};
	TArray<FLampSlot> LampSlots;
	TArray<TWeakObjectPtr<UMaterialInstanceDynamic>> PaintMIDs;
	float LastLampKey = -1.0f;
	bool bHeadlampIES = false;
	float BeamFlipU = 1.0f; // IES variant 270 = horizontal cut-off with left kick-up (verified at dusk)
	float BeamFlipV = 1.0f;
	void ApplyHeadlampPattern();
	void SetupLiveCluster();
	void SetupLiveInstruments(const FNZCarSpec& Spec);
	void TickLiveInstruments(float DeltaSeconds);
	TWeakObjectPtr<UMaterialInstanceDynamic> GaugeMID;
	float ClusterTimer = 0.0f;

	FVector WheelBaseLocations[4];
	float WheelRadiusCm[4] = { 35.f, 35.f, 35.f, 35.f };
	float PhysAxleZ[4] = { 32.f, 32.f, 32.f, 32.f }; // physics wheel rest centre Z in actor space
	float BodyZ = -3.0f;
	bool bBodyZInit = false;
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
