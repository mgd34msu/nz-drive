#include "Vehicles/NZVehicleAudioComponent.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"

UNZVehicleAudioComponent::UNZVehicleAudioComponent(const FObjectInitializer& ObjectInitializer)
	: Super(ObjectInitializer)
{
	bAutoActivate = true;
	bIsUISound = false;
	NumChannels = 2;
}

void UNZVehicleAudioComponent::UpdateTelemetry(float InRPM, float InThrottle, float InSpeedKph, float InSlipDeg, float InWaterDepthCm, bool bInHydrolocked)
{
	TargetRPM.Store(FMath::Clamp(InRPM, 650.0f, 9500.0f));
	TargetThrottle.Store(FMath::Clamp(InThrottle, 0.0f, 1.0f));
	TargetSpeedKph.Store(FMath::Clamp(InSpeedKph, 0.0f, 400.0f));
	TargetSlipDeg.Store(FMath::Clamp(InSlipDeg, 0.0f, 60.0f));
	TargetWaterDepthCm.Store(FMath::Clamp(InWaterDepthCm, 0.0f, 250.0f));
	bHydrolocked.Store(bInHydrolocked);
}

bool UNZVehicleAudioComponent::LoadWavPCM16Mono(const FString& FilePath, FLoopBuffer& OutBuf)
{
	TArray<uint8> Bytes;
	if (!FFileHelper::LoadFileToArray(Bytes, *FilePath) || Bytes.Num() < 44)
	{
		return false;
	}
	const uint8* Data = Bytes.GetData();
	if (FMemory::Memcmp(Data, "RIFF", 4) != 0 || FMemory::Memcmp(Data + 8, "WAVE", 4) != 0)
	{
		return false;
	}

	uint16 Channels = 1;
	uint32 SampleRate = 44100;
	uint16 BitsPerSample = 16;
	int32 DataOffset = -1;
	int32 DataSize = 0;

	int32 Pos = 12;
	while (Pos + 8 <= Bytes.Num())
	{
		const uint32 ChunkSize = *reinterpret_cast<const uint32*>(Data + Pos + 4);
		if (FMemory::Memcmp(Data + Pos, "fmt ", 4) == 0 && Pos + 24 <= Bytes.Num())
		{
			Channels = *reinterpret_cast<const uint16*>(Data + Pos + 10);
			SampleRate = *reinterpret_cast<const uint32*>(Data + Pos + 12);
			BitsPerSample = *reinterpret_cast<const uint16*>(Data + Pos + 22);
		}
		else if (FMemory::Memcmp(Data + Pos, "data", 4) == 0)
		{
			DataOffset = Pos + 8;
			DataSize = FMath::Min<int32>(ChunkSize, Bytes.Num() - DataOffset);
			break;
		}
		Pos += 8 + ChunkSize + (ChunkSize & 1);
	}

	if (DataOffset < 0 || DataSize <= 0 || BitsPerSample != 16 || Channels == 0)
	{
		return false;
	}

	const int32 NumFrames = DataSize / (2 * Channels);
	OutBuf.Samples.SetNumUninitialized(NumFrames);
	OutBuf.SampleRate = static_cast<float>(SampleRate);
	const int16* PCM = reinterpret_cast<const int16*>(Data + DataOffset);
	for (int32 i = 0; i < NumFrames; ++i)
	{
		float Sum = 0.0f;
		for (int32 c = 0; c < Channels; ++c)
		{
			Sum += static_cast<float>(PCM[i * Channels + c]) / 32768.0f;
		}
		OutBuf.Samples[i] = Sum / static_cast<float>(Channels);
	}
	return NumFrames > 256;
}

float UNZVehicleAudioComponent::FLoopBuffer::SampleCubic(double Pos) const
{
	const int32 N = Samples.Num();
	if (N <= 4) return 0.0f;
	const double Wrapped = FMath::Fmod(Pos, static_cast<double>(N));
	const double P = (Wrapped < 0.0) ? (Wrapped + static_cast<double>(N)) : Wrapped;
	const int32 i1 = static_cast<int32>(P);
	const float t = static_cast<float>(P - static_cast<double>(i1));
	const int32 i0 = (i1 - 1 + N) % N;
	const int32 i2 = (i1 + 1) % N;
	const int32 i3 = (i1 + 2) % N;

	const float y0 = Samples[i0];
	const float y1 = Samples[i1];
	const float y2 = Samples[i2];
	const float y3 = Samples[i3];

	// 4-point Catmull-Rom cubic interpolation for silky artifact-free pitch sweeps
	const float c0 = y1;
	const float c1 = 0.5f * (y2 - y0);
	const float c2 = y0 - 2.5f * y1 + 2.0f * y2 - 0.5f * y3;
	const float c3 = 0.5f * (y3 - y0) + 1.5f * (y1 - y2);
	return ((c3 * t + c2) * t + c1) * t + c0;
}

bool UNZVehicleAudioComponent::Init(int32& SampleRate)
{
	NumChannels = 2;
	CurrentSampleRate = (SampleRate > 0) ? static_cast<float>(SampleRate) : 48000.0f;

	const FString AudioDir = FPaths::ProjectContentDir() / TEXT("NZData/Audio");
	// Calibrated RPM centers matching the 6 real recorded racing engine loops (idle -> 9000 RPM Ferrari V8!)
	static const float BandBaseRPMs[NumEngineBands] = { 1250.0f, 2400.0f, 3600.0f, 5100.0f, 6800.0f, 8400.0f };

	int32 LoadedBands = 0;
	for (int32 b = 0; b < NumEngineBands; ++b)
	{
		const FString Path = AudioDir / FString::Printf(TEXT("engine_rpm_%d.wav"), b);
		EngineBands[b].BaseRPM = BandBaseRPMs[b];
		EngineBands[b].PlayHead = b * 1731.0; // Decorrelate loop phases across bands
		if (LoadWavPCM16Mono(Path, EngineBands[b]))
		{
			++LoadedBands;
		}
	}
	bHasRecordedEngine = (LoadedBands == NumEngineBands);
	bHasRecordedSkid = LoadWavPCM16Mono(AudioDir / TEXT("tire_skid.wav"), TireSkidBuf);

	UE_LOG(LogTemp, Log, TEXT("[NZVehicleAudio] Initialized Stereo %.0fHz | RecordedEngineBands=%d/%d | RecordedSkid=%s"),
		CurrentSampleRate, LoadedBands, NumEngineBands, bHasRecordedSkid ? TEXT("YES") : TEXT("NO"));
	return true;
}

int32 UNZVehicleAudioComponent::OnGenerateAudio(float* OutAudio, int32 NumSamples)
{
	const int32 NumFrames = NumSamples / 2;
	const float InvSR = 1.0f / FMath::Max(CurrentSampleRate, 8000.0f);
	const float GoalRPM = TargetRPM.Load();
	const float GoalThr = TargetThrottle.Load();
	const float SpeedKph = TargetSpeedKph.Load();
	const float SlipDeg = TargetSlipDeg.Load();
	const float WaterCm = TargetWaterDepthCm.Load();
	const bool bLocked = bHydrolocked.Load();

	const float RoadGain = (WaterCm < 4.0f)
		? FMath::Clamp(SpeedKph / 160.0f, 0.0f, 1.0f) * 0.11f
		: 0.0f;
	const float WindGain = FMath::Clamp((SpeedKph - 55.0f) / 220.0f, 0.0f, 1.0f) * 0.15f;
	const float SkidGain = (WaterCm < 5.0f && SpeedKph > 18.0f)
		? FMath::Clamp((SlipDeg - 7.0f) / 22.0f, 0.0f, 1.0f) * 0.34f
		: 0.0f;
	const float WaterGain = (WaterCm > 4.0f)
		? FMath::Clamp(WaterCm / 70.0f, 0.0f, 1.0f) * FMath::Clamp(0.25f + SpeedKph / 85.0f, 0.25f, 1.0f) * 0.32f
		: 0.0f;

	for (int32 f = 0; f < NumFrames; ++f)
	{
		PrevRPM = SmoothRPM;
		PrevThrottle = SmoothThrottle;
		SmoothRPM += (GoalRPM - SmoothRPM) * 0.0014f;
		SmoothThrottle += (GoalThr - SmoothThrottle) * 0.0022f;

		// Fast LCG white noise + Paul Kellet 3-pole pink noise filter (warm natural aero/asphalt texture, zero harsh hiss!)
		NoiseSeed = NoiseSeed * 1664525u + 1013904223u;
		const float White = static_cast<int32>(NoiseSeed) / 2147483648.0f;
		PinkB0 = 0.99765f * PinkB0 + White * 0.0990460f;
		PinkB1 = 0.96300f * PinkB1 + White * 0.2965164f;
		PinkB2 = 0.57000f * PinkB2 + White * 1.0526913f;
		const float Pink = (PinkB0 + PinkB1 + PinkB2 + White * 0.1848f) * 0.22f;

		// 1. 6-Band Real Recorded Multi-RPM Engine Sample Playback (Equal-Power Crossfade + Cubic Pitch Tracking!)
		float EngineOut = 0.0f;
		if (!bLocked && bHasRecordedEngine)
		{
			// Find bounding RPM bands around SmoothRPM
			int32 Lo = 0;
			for (int32 b = 0; b < NumEngineBands - 1; ++b)
			{
				if (SmoothRPM >= EngineBands[b].BaseRPM)
				{
					Lo = b;
				}
			}
			const int32 Hi = FMath::Min(Lo + 1, NumEngineBands - 1);
			const float LoRPM = EngineBands[Lo].BaseRPM;
			const float HiRPM = EngineBands[Hi].BaseRPM;
			const float Alpha = (Hi > Lo)
				? FMath::Clamp((SmoothRPM - LoRPM) / FMath::Max(HiRPM - LoRPM, 1.0f), 0.0f, 1.0f)
				: 0.0f;

			// Equal-power sin/cos crossfade preserves rich exhaust energy across band boundaries!
			const float WLo = FMath::Cos(Alpha * HALF_PI);
			const float WHi = FMath::Sin(Alpha * HALF_PI);

			const double StepLo = static_cast<double>(FMath::Clamp(SmoothRPM / LoRPM, 0.55f, 1.85f)) * (EngineBands[Lo].SampleRate * InvSR);
			EngineBands[Lo].PlayHead += StepLo;
			const float SLo = EngineBands[Lo].SampleCubic(EngineBands[Lo].PlayHead);

			float Mix = SLo * WLo;
			if (Hi != Lo)
			{
				const double StepHi = static_cast<double>(FMath::Clamp(SmoothRPM / HiRPM, 0.55f, 1.85f)) * (EngineBands[Hi].SampleRate * InvSR);
				EngineBands[Hi].PlayHead += StepHi;
				const float SHi = EngineBands[Hi].SampleCubic(EngineBands[Hi].PlayHead);
				Mix += SHi * WHi;
			}

			// Throttle-driven exhaust valve resonance filter:
			// Closed throttle / idle -> warm muffled bass (~420 Hz cutoff); WOT -> snarling open exhaust (~6500 Hz + mild warm saturation!)
			const float RPMFrac = FMath::Clamp((SmoothRPM - 900.0f) / 8100.0f, 0.0f, 1.0f);
			const float CutoffHz = FMath::Lerp(480.0f + RPMFrac * 900.0f, 2800.0f + RPMFrac * 5200.0f, SmoothThrottle);
			const float AlphaLP = FMath::Clamp(TWO_PI * CutoffHz * InvSR / (1.0f + TWO_PI * CutoffHz * InvSR), 0.02f, 0.92f);
			ExhLP1 += (Mix - ExhLP1) * AlphaLP;
			ExhLP2 += (ExhLP1 - ExhLP2) * AlphaLP;

			const float Drive = 1.05f + SmoothThrottle * 1.15f + RPMFrac * 0.45f;
			const float Shaped = FMath::Tanh(ExhLP2 * Drive);
			const float Gain = 0.24f + 0.34f * SmoothThrottle + 0.14f * RPMFrac;
			EngineOut = Shaped * Gain;

			// Authentic Ferrari V8 off-throttle exhaust overrun crackles/pops (> 3600 RPM & lifting off gas!)
			const bool bOverrun = (SmoothRPM > 3600.0f && SmoothThrottle < 0.08f && (PrevRPM - SmoothRPM) > 0.02f);
			PopTimer -= InvSR;
			if (bOverrun && PopTimer <= 0.0f)
			{
				NoiseSeed = NoiseSeed * 1664525u + 1013904223u;
				if ((NoiseSeed & 0xFFu) < 42u)
				{
					PopEnv = 0.22f + 0.18f * RPMFrac;
					PopTimer = 0.055f + (static_cast<float>(NoiseSeed & 0x7Fu) / 127.0f) * 0.11f;
				}
			}
			if (PopEnv > 0.001f)
			{
				EngineOut += Pink * PopEnv * 1.4f;
				PopEnv *= FMath::Exp(-38.0f * InvSR);
			}
		}

		// 2. Real Recorded Tire Squeal / Skid Sample Loop (ZERO 880Hz sine wave!)
		float SkidOut = 0.0f;
		if (SkidGain > 0.001f && bHasRecordedSkid)
		{
			const float SkidPitch = 0.88f + 0.28f * FMath::Clamp(SlipDeg / 35.0f, 0.0f, 1.0f) + 0.12f * FMath::Clamp(SpeedKph / 180.0f, 0.0f, 1.0f);
			TireSkidBuf.PlayHead += static_cast<double>(SkidPitch) * (TireSkidBuf.SampleRate * InvSR);
			SkidOut = TireSkidBuf.SampleCubic(TireSkidBuf.PlayHead) * SkidGain;
		}

		// 3. Asphalt Tire Roll Rumble + Smooth Alpine Wind Rush + Lake Water Splash
		RoadLP += (Pink - RoadLP) * 0.028f;
		const float RoadOut = RoadLP * RoadGain;

		WindLP1 += (Pink - WindLP1) * 0.065f;
		WindLP2 += (WindLP1 - WindLP2) * 0.065f;
		const float WindOut = WindLP2 * WindGain;

		WaterLP += (Pink - WaterLP) * 0.14f;
		const float WaterOut = WaterLP * WaterGain;

		// Subtle 0.6ms stereo exhaust/environment decorrelation so audio feels wide & cinematic in headphones/speakers!
		const float MonoSum = EngineOut + RoadOut + WindOut + SkidOut + WaterOut;
		StereoDelay[StereoDelayIdx] = EngineOut * 0.85f + WindOut;
		const int32 ReadIdx = (StereoDelayIdx - 28 + 64) & 63;
		const float RightSub = StereoDelay[ReadIdx] + RoadOut + SkidOut * 0.92f + WaterOut;
		StereoDelayIdx = (StereoDelayIdx + 1) & 63;

		OutAudio[f * 2 + 0] = FMath::Clamp(MonoSum, -0.90f, 0.90f);
		OutAudio[f * 2 + 1] = FMath::Clamp(RightSub, -0.90f, 0.90f);
	}

	return NumSamples;
}
