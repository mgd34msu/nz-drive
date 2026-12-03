#include "World/NZWaterSurface.h"

#include "IImageWrapper.h"
#include "IImageWrapperModule.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Modules/ModuleManager.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace NZWater
{
	struct FRaster
	{
		int32 W = 0, H = 0;
		double X0 = 0, Y0 = 0, DX = 1, DY = 1;
		TArray<uint16> Level;   // 0 = dry
		TArray<uint8> Flow;     // RGBA
		bool bTried = false;
		bool bOk = false;
	};
	static FRaster GData;

	static bool LoadPng(const FString& Path, ERGBFormat Fmt, int32 Bits, TArray64<uint8>& Out, int32& W, int32& H)
	{
		TArray<uint8> Bytes;
		if (!FFileHelper::LoadFileToArray(Bytes, *Path)) return false;
		IImageWrapperModule& M = FModuleManager::LoadModuleChecked<IImageWrapperModule>(FName("ImageWrapper"));
		TSharedPtr<IImageWrapper> Wr = M.CreateImageWrapper(EImageFormat::PNG);
		if (!Wr.IsValid() || !Wr->SetCompressed(Bytes.GetData(), Bytes.Num())) return false;
		W = Wr->GetWidth();
		H = Wr->GetHeight();
		return Wr->GetRaw(Fmt, Bits, Out);
	}

	static bool Load()
	{
		FRaster& R = GData;
		R = FRaster();
		R.bTried = true;
		const FString Dir = FPaths::Combine(FPaths::ProjectContentDir(), TEXT("NZData"));
		FString Json;
		if (!FFileHelper::LoadFileToString(Json, *FPaths::Combine(Dir, TEXT("water_surface_4m.json"))))
		{
			UE_LOG(LogTemp, Warning, TEXT("[NZWaterSurface] water_surface_4m.json missing; no water query"));
			return false;
		}
		TSharedPtr<FJsonObject> Obj;
		if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json), Obj) || !Obj.IsValid()) return false;
		R.X0 = Obj->GetNumberField(TEXT("x0_cm"));
		R.Y0 = Obj->GetNumberField(TEXT("y0_cm"));
		R.DX = Obj->GetNumberField(TEXT("dx_cm"));
		R.DY = Obj->GetNumberField(TEXT("dy_cm"));
		TArray64<uint8> Raw;
		int32 W = 0, H = 0;
		if (!LoadPng(FPaths::Combine(Dir, TEXT("water_surface_4m.png")), ERGBFormat::Gray, 16, Raw, W, H) || Raw.Num() != (int64)W * H * 2)
		{
			UE_LOG(LogTemp, Warning, TEXT("[NZWaterSurface] cannot decode water_surface_4m.png"));
			return false;
		}
		R.W = W; R.H = H;
		R.Level.SetNumUninitialized(W * H);
		FMemory::Memcpy(R.Level.GetData(), Raw.GetData(), (SIZE_T)W * H * 2);
		Raw.Empty();
		int32 FW = 0, FH = 0;
		if (LoadPng(FPaths::Combine(Dir, TEXT("water_flow_4m.png")), ERGBFormat::RGBA, 8, Raw, FW, FH) && FW == W && FH == H)
		{
			R.Flow.SetNumUninitialized(W * H * 4);
			FMemory::Memcpy(R.Flow.GetData(), Raw.GetData(), (SIZE_T)W * H * 4);
		}
		R.bOk = true;
		UE_LOG(LogTemp, Log, TEXT("[NZWaterSurface] loaded %dx%d water surface (%.1f x %.1f cm cells), flow %s"), W, H, R.DX, R.DY,
			R.Flow.Num() ? TEXT("yes") : TEXT("no"));
		return true;
	}

	static bool Ensure()
	{
		if (!GData.bTried) Load();
		return GData.bOk;
	}
}

bool UNZWaterSurface::ReloadWaterData()
{
	return NZWater::Load();
}

bool UNZWaterSurface::GetWaterSurfaceZ(float XCm, float YCm, float& OutSurfaceZCm)
{
	using namespace NZWater;
	OutSurfaceZCm = -1e9f;
	if (!Ensure()) return false;
	const FRaster& R = GData;
	const double fi = (XCm - R.X0) / R.DX;
	const double fj = (YCm - R.Y0) / R.DY;
	const int32 i0 = FMath::FloorToInt(fi), j0 = FMath::FloorToInt(fj);
	if (i0 < -1 || j0 < -1 || i0 >= R.W || j0 >= R.H) return false;
	// bilinear over the wet neighbours (dry samples carry no level)
	double Sum = 0, WSum = 0;
	const double tx = fi - i0, ty = fj - j0;
	for (int32 dj = 0; dj <= 1; ++dj)
	{
		for (int32 di = 0; di <= 1; ++di)
		{
			const int32 i = i0 + di, j = j0 + dj;
			if (i < 0 || j < 0 || i >= R.W || j >= R.H) continue;
			const uint16 V = R.Level[j * R.W + i];
			if (V == 0) continue;
			const double w = (di ? tx : 1 - tx) * (dj ? ty : 1 - ty);
			Sum += w * (25000.0 + V);
			WSum += w;
		}
	}
	if (WSum < 0.25) return false;  // the point is mostly over dry samples
	OutSurfaceZCm = (float)(Sum / WSum);
	return true;
}

FVector2D UNZWaterSurface::GetWaterFlow(float XCm, float YCm, float& OutWhiteWater)
{
	using namespace NZWater;
	OutWhiteWater = 0.f;
	if (!Ensure() || GData.Flow.Num() == 0) return FVector2D::ZeroVector;
	const FRaster& R = GData;
	const int32 i = FMath::RoundToInt((XCm - R.X0) / R.DX), j = FMath::RoundToInt((YCm - R.Y0) / R.DY);
	if (i < 0 || j < 0 || i >= R.W || j >= R.H) return FVector2D::ZeroVector;
	const uint8* P = &R.Flow[(j * R.W + i) * 4];
	OutWhiteWater = P[2] / 255.f;
	return FVector2D((P[0] - 127.5f) / 127.5f, (P[1] - 127.5f) / 127.5f);
}
