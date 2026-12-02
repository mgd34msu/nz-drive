#pragma once

#include "CoreMinimal.h"
#include "Components/SynthComponent.h"
#include "NZVehicleAudioComponent.generated.h"

/**
 * AAA Multi-Band Recorded Sample Vehicle Audio Engine (Stereo 48kHz):
 *  - 6-band real recorded PCM engine loops crossfaded by RPM with continuous pitch tracking
 *    and throttle-driven resonant exhaust/intake filtering + decel overrun crackles
 *  - Real recorded tire skid/squeal loop modulated by slip angle & speed
 *  - Pink-filtered asphalt road roll rumble, aerodynamic wind rush, and lake water splash
 *  - Drop-in WAV bank under Content/NZData/Audio/ (engine_rpm_0..5.wav, tire_skid.wav)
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
	struct FLoopBuffer
	{
		TArray<float> Samples;
		float SampleRate = 44100.0f;
		float BaseRPM = 1000.0f;
		double PlayHead = 0.0;

		float SampleCubic(double Pos) const;
	};

	static bool LoadWavPCM16Mono(const FString& FilePath, FLoopBuffer& OutBuf);

	// Atomic telemetry updated on GameThread, read lock-free on AudioThread
	TAtomic<float> TargetRPM{ 950.0f };
	TAtomic<float> TargetThrottle{ 0.0f };
	TAtomic<float> TargetSpeedKph{ 0.0f };
	TAtomic<float> TargetSlipDeg{ 0.0f };
	TAtomic<float> TargetWaterDepthCm{ 0.0f };
	TAtomic<bool> bHydrolocked{ false };

	// Recorded sample banks (populated once in Init before audio thread renders)
	static constexpr int32 NumEngineBands = 6;
	FLoopBuffer EngineBands[NumEngineBands];
	FLoopBuffer TireSkidBuf;
	bool bHasRecordedEngine = false;
	bool bHasRecordedSkid = false;

	// Audio-thread DSP state
	float CurrentSampleRate = 48000.0f;
	float SmoothRPM = 950.0f;
	float PrevRPM = 950.0f;
	float SmoothThrottle = 0.0f;
	float PrevThrottle = 0.0f;

	// 2-pole SVF exhaust tone & pink-noise road/wind/water filters
	float ExhLP1 = 0.0f;
	float ExhLP2 = 0.0f;
	float PinkB0 = 0.0f, PinkB1 = 0.0f, PinkB2 = 0.0f;
	float RoadLP = 0.0f;
	float WindLP1 = 0.0f, WindLP2 = 0.0f;
	float WaterLP = 0.0f;
	float PopEnv = 0.0f;
	float PopTimer = 0.0f;
	float StereoDelay[64] = {};
	int32 StereoDelayIdx = 0;
	uint32 NoiseSeed = 0x9E3779B9u;
};
