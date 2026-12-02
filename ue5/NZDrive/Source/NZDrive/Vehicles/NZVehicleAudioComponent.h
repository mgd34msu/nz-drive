#pragma once

#include "CoreMinimal.h"
#include "Components/SynthComponent.h"
#include "NZVehicleAudioComponent.generated.h"

/**
 * Procedural Real-Time Ferrari Engine Exhaust, Alpine Wind Rush, Tire Screech & Water Wading Synth.
 * Runs lock-free on UE5's AudioMixer thread with zero external WAV dependencies!
 */
UCLASS(ClassGroup=(Audio), meta=(BlueprintSpawnableComponent))
class NZDRIVE_API UNZVehicleAudioComponent : public USynthComponent
{
	GENERATED_BODY()

public:
	UNZVehicleAudioComponent(const FObjectInitializer& ObjectInitializer);

	void UpdateTelemetry(float InRPM, float InThrottle, float InSpeedKph, float InSlipDeg, float InWaterDepthCm, bool bInHydrolocked);

protected:
	virtual bool Init(int32& SampleRate) override;
	virtual int32 OnGenerateAudio(float* OutAudio, int32 NumSamples) override;

private:
	// Atomic telemetry updated on GameThread, read lock-free on AudioThread
	TAtomic<float> TargetRPM{ 950.0f };
	TAtomic<float> TargetThrottle{ 0.0f };
	TAtomic<float> TargetSpeedKph{ 0.0f };
	TAtomic<float> TargetSlipDeg{ 0.0f };
	TAtomic<float> TargetWaterDepthCm{ 0.0f };
	TAtomic<bool> bHydrolocked{ false };

	// Audio-thread oscillator & filter state
	float CurrentSampleRate = 48000.0f;
	float SmoothRPM = 950.0f;
	float SmoothThrottle = 0.0f;
	float PhaseMain = 0.0f;
	float PhaseSub = 0.0f;
	float PhaseScreech = 0.0f;
	float WindLP = 0.0f;
	float WaterLP = 0.0f;
	uint32 NoiseSeed = 0x9E3779B9u;
};
