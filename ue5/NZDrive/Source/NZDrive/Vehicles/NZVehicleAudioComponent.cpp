#include "Vehicles/NZVehicleAudioComponent.h"

UNZVehicleAudioComponent::UNZVehicleAudioComponent(const FObjectInitializer& ObjectInitializer)
	: Super(ObjectInitializer)
{
	bAutoActivate = true;
	bIsUISound = false;
	NumChannels = 1;
}

void UNZVehicleAudioComponent::UpdateTelemetry(float InRPM, float InThrottle, float InSpeedKph, float InSlipDeg, float InWaterDepthCm, bool bInHydrolocked)
{
	TargetRPM.Store(FMath::Clamp(InRPM, 600.0f, 9500.0f));
	TargetThrottle.Store(FMath::Clamp(InThrottle, 0.0f, 1.0f));
	TargetSpeedKph.Store(FMath::Clamp(InSpeedKph, 0.0f, 400.0f));
	TargetSlipDeg.Store(FMath::Clamp(InSlipDeg, 0.0f, 60.0f));
	TargetWaterDepthCm.Store(FMath::Clamp(InWaterDepthCm, 0.0f, 250.0f));
	bHydrolocked.Store(bInHydrolocked);
}

bool UNZVehicleAudioComponent::Init(int32& SampleRate)
{
	NumChannels = 1;
	CurrentSampleRate = (SampleRate > 0) ? static_cast<float>(SampleRate) : 48000.0f;
	return true;
}

int32 UNZVehicleAudioComponent::OnGenerateAudio(float* OutAudio, int32 NumSamples)
{
	const float InvSR = 1.0f / FMath::Max(CurrentSampleRate, 8000.0f);
	const float GoalRPM = TargetRPM.Load();
	const float GoalThr = TargetThrottle.Load();
	const float SpeedKph = TargetSpeedKph.Load();
	const float SlipDeg = TargetSlipDeg.Load();
	const float WaterCm = TargetWaterDepthCm.Load();
	const bool bLocked = bHydrolocked.Load();

	const float WindGain = FMath::Clamp((SpeedKph - 65.0f) / 240.0f, 0.0f, 1.0f) * 0.14f;
	const float ScreechGain = (WaterCm < 5.0f && SpeedKph > 25.0f)
		? FMath::Clamp((SlipDeg - 9.0f) / 24.0f, 0.0f, 1.0f) * 0.16f
		: 0.0f;
	const float WaterGain = (WaterCm > 4.0f)
		? FMath::Clamp(WaterCm / 70.0f, 0.0f, 1.0f) * FMath::Clamp(0.25f + SpeedKph / 90.0f, 0.25f, 1.0f) * 0.28f
		: 0.0f;

	for (int32 i = 0; i < NumSamples; ++i)
	{
		// Smooth RPM & throttle per sample for silky pitch sweeps
		SmoothRPM += (GoalRPM - SmoothRPM) * 0.0012f;
		SmoothThrottle += (GoalThr - SmoothThrottle) * 0.0018f;

		// Fast LCG white noise [-1..+1]
		NoiseSeed = NoiseSeed * 1664525u + 1013904223u;
		const float White = (static_cast<int32>(NoiseSeed) / 2147483648.0f);

		// 1. Ferrari 120-deg V6 / Flat-Plane Exotic Exhaust Harmonics (firing freq = RPM / 60 * 3)
		float EngineOut = 0.0f;
		if (!bLocked)
		{
			const float FireHz = (SmoothRPM / 60.0f) * 3.0f;
			PhaseMain += FireHz * InvSR;
			if (PhaseMain >= 1.0f) PhaseMain -= 1.0f;
			PhaseSub += (FireHz * 0.5f) * InvSR;
			if (PhaseSub >= 1.0f) PhaseSub -= 1.0f;

			const float P = PhaseMain * TWO_PI;
			const float PS = PhaseSub * TWO_PI;
			const float Harm =
				0.42f * FMath::Sin(PS) +
				0.55f * FMath::Sin(P) +
				0.34f * FMath::Sin(P * 2.0f + 0.4f) +
				(0.18f + 0.26f * SmoothThrottle) * FMath::Sin(P * 3.0f + 0.9f) +
				(0.10f + 0.18f * SmoothThrottle) * FMath::Sin(P * 4.0f) +
				(0.05f + 0.12f * SmoothThrottle) * FMath::Sin(P * 6.0f);

			// Warm exhaust resonance soft-clipping (richer howl on full throttle!)
			const float Drive = 1.15f + SmoothThrottle * 1.45f;
			const float Driven = FMath::Tanh(Harm * Drive);
			const float Vol = 0.10f + 0.16f * SmoothThrottle + 0.08f * FMath::Clamp((SmoothRPM - 3000.0f) / 5500.0f, 0.0f, 1.0f);
			EngineOut = Driven * Vol;
		}

		// 2. Alpine Wind Rush (low-pass filtered noise at high speed)
		WindLP += (White - WindLP) * 0.045f;
		const float WindOut = WindLP * WindGain;

		// 3. Tire Drift Screech (modulated high-Q resonant squeal ~880-1150 Hz)
		float ScreechOut = 0.0f;
		if (ScreechGain > 0.001f)
		{
			const float ScreechHz = 860.0f + 220.0f * FMath::Clamp(SlipDeg / 30.0f, 0.0f, 1.0f) + White * 35.0f;
			PhaseScreech += ScreechHz * InvSR;
			if (PhaseScreech >= 1.0f) PhaseScreech -= 1.0f;
			ScreechOut = FMath::Sin(PhaseScreech * TWO_PI) * (0.75f + 0.25f * White) * ScreechGain;
		}

		// 4. Glacial Lake Water Wading / Splash Roar
		WaterLP += (White - WaterLP) * 0.11f;
		const float WaterOut = WaterLP * WaterGain;

		OutAudio[i] = FMath::Clamp(EngineOut + WindOut + ScreechOut + WaterOut, -0.85f, 0.85f);
	}
	return NumSamples;
}
