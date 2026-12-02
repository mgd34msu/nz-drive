#include "UI/NZHorizonHUD.h"
#include "Vehicles/NZChaosVehiclePawn.h"
#include "Vehicles/NZVehicleData.h"
#include "Gameplay/NZHorizonGameMode.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Engine/Texture2D.h"
#include "CanvasItem.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

static void DrawFilledQuad(UCanvas* Canvas, const FVector2D& P0, const FVector2D& P1, const FVector2D& P2, const FVector2D& P3, const FLinearColor& Color)
{
	if (!Canvas || !Canvas->Canvas) return;
	TArray<FCanvasUVTri> Tris;
	Tris.SetNum(2);
	Tris[0].V0_Pos = P0; Tris[0].V1_Pos = P1; Tris[0].V2_Pos = P2;
	Tris[1].V0_Pos = P0; Tris[1].V1_Pos = P2; Tris[1].V2_Pos = P3;
	for (FCanvasUVTri& T : Tris)
	{
		T.V0_UV = T.V1_UV = T.V2_UV = FVector2D(0.5f, 0.5f);
		T.V0_Color = T.V1_Color = T.V2_Color = Color;
	}
	FCanvasTriangleItem Item(Tris, GWhiteTexture);
	Item.BlendMode = SE_BLEND_Translucent;
	Canvas->DrawItem(Item);
}

static void DrawFilledTri(UCanvas* Canvas, const FVector2D& P0, const FVector2D& P1, const FVector2D& P2, const FLinearColor& Color)
{
	if (!Canvas || !Canvas->Canvas) return;
	TArray<FCanvasUVTri> Tris;
	Tris.SetNum(1);
	Tris[0].V0_Pos = P0; Tris[0].V1_Pos = P1; Tris[0].V2_Pos = P2;
	Tris[0].V0_UV = Tris[0].V1_UV = Tris[0].V2_UV = FVector2D(0.5f, 0.5f);
	Tris[0].V0_Color = Tris[0].V1_Color = Tris[0].V2_Color = Color;
	FCanvasTriangleItem Item(Tris, GWhiteTexture);
	Item.BlendMode = SE_BLEND_Translucent;
	Canvas->DrawItem(Item);
}

static void DrawFilledDisc(UCanvas* Canvas, float CX, float CY, float Radius, int32 Segs, const FLinearColor& Color)
{
	if (!Canvas || !Canvas->Canvas || Radius <= 0.5f) return;
	TArray<FCanvasUVTri> Tris;
	Tris.Reserve(Segs);
	const FVector2D Center(CX, CY);
	for (int32 i = 0; i < Segs; ++i)
	{
		const float A0 = (2.0f * PI * i) / Segs;
		const float A1 = (2.0f * PI * (i + 1)) / Segs;
		FCanvasUVTri Tri;
		Tri.V0_Pos = Center;
		Tri.V1_Pos = FVector2D(CX + FMath::Cos(A0) * Radius, CY + FMath::Sin(A0) * Radius);
		Tri.V2_Pos = FVector2D(CX + FMath::Cos(A1) * Radius, CY + FMath::Sin(A1) * Radius);
		Tri.V0_UV = Tri.V1_UV = Tri.V2_UV = FVector2D(0.5f, 0.5f);
		Tri.V0_Color = Tri.V1_Color = Tri.V2_Color = Color;
		Tris.Add(Tri);
	}
	FCanvasTriangleItem Item(Tris, GWhiteTexture);
	Item.BlendMode = SE_BLEND_Translucent;
	Canvas->DrawItem(Item);
}

static void DrawThickSegment(UCanvas* Canvas, const FVector2D& A, const FVector2D& B, float Width, const FLinearColor& Color)
{
	const FVector2D D = B - A;
	const float Len = D.Size();
	if (Len < 0.25f) return;
	const FVector2D N(-D.Y / Len * (Width * 0.5f), D.X / Len * (Width * 0.5f));
	DrawFilledQuad(Canvas, A - N, A + N, B + N, B - N, Color);
}

// Bespoke italicized chamfered motorsport vector digit (Forza Horizon / GT7 LCD speedometer typography!)
static void DrawMotorsportChar(UCanvas* Canvas, TCHAR Ch, float X, float Y, float W, float H, float T, float Slant, const FLinearColor& Col)
{
	auto SlantPt = [&](float ux, float uy) -> FVector2D
	{
		return FVector2D(X + ux * W + (1.0f - uy) * Slant, Y + uy * H);
	};
	auto SegH = [&](float uy, float x0, float x1)
	{
		const float ht = T * 0.5f / H;
		DrawFilledQuad(Canvas, SlantPt(x0, uy - ht), SlantPt(x1, uy - ht), SlantPt(x1, uy + ht), SlantPt(x0, uy + ht), Col);
	};
	auto SegV = [&](float ux, float y0, float y1)
	{
		const float wt = T * 0.5f / W;
		DrawFilledQuad(Canvas, SlantPt(ux - wt, y0), SlantPt(ux + wt, y0), SlantPt(ux + wt, y1), SlantPt(ux - wt, y1), Col);
	};

	// Standard 7-segment bitmask: bit0=top, bit1=topR, bit2=botR, bit3=bot, bit4=botL, bit5=topL, bit6=mid
	uint8 Mask = 0;
	switch (Ch)
	{
	case '0': Mask = 0b0111111; break;
	case '1': Mask = 0b0000110; break;
	case '2': Mask = 0b1011011; break;
	case '3': Mask = 0b1001111; break;
	case '4': Mask = 0b1100110; break;
	case '5': Mask = 0b1101101; break;
	case '6': Mask = 0b1111101; break;
	case '7': Mask = 0b0000111; break;
	case '8': Mask = 0b1111111; break;
	case '9': Mask = 0b1101111; break;
	case 'N':
		SegV(0.10f, 0.06f, 0.94f);
		SegV(0.90f, 0.06f, 0.94f);
		DrawThickSegment(Canvas, SlantPt(0.12f, 0.10f), SlantPt(0.88f, 0.90f), T * 0.92f, Col);
		return;
	case 'R':
		SegV(0.10f, 0.06f, 0.94f);
		SegH(0.08f, 0.08f, 0.86f);
		SegH(0.50f, 0.08f, 0.86f);
		SegV(0.88f, 0.08f, 0.50f);
		DrawThickSegment(Canvas, SlantPt(0.45f, 0.50f), SlantPt(0.90f, 0.92f), T * 0.95f, Col);
		return;
	default:
		return;
	}
	const float G = 0.06f;
	if (Mask & (1 << 0)) SegH(0.07f, 0.12f, 0.88f);
	if (Mask & (1 << 1)) SegV(0.90f, 0.09f + G * 0.3f, 0.48f);
	if (Mask & (1 << 2)) SegV(0.90f, 0.52f, 0.91f - G * 0.3f);
	if (Mask & (1 << 3)) SegH(0.93f, 0.12f, 0.88f);
	if (Mask & (1 << 4)) SegV(0.10f, 0.52f, 0.91f - G * 0.3f);
	if (Mask & (1 << 5)) SegV(0.10f, 0.09f + G * 0.3f, 0.48f);
	if (Mask & (1 << 6)) SegH(0.50f, 0.14f, 0.86f);
}

static void DrawMotorsportString(UCanvas* Canvas, const FString& Str, float CenterX, float TopY, float CharW, float CharH, float Thick, float Slant, const FLinearColor& Col)
{
	const float Gap = CharW * 0.28f;
	const float TotalW = Str.Len() * CharW + FMath::Max(0, Str.Len() - 1) * Gap;
	float CurX = CenterX - TotalW * 0.5f;
	for (int32 i = 0; i < Str.Len(); ++i)
	{
		DrawMotorsportChar(Canvas, Str[i], CurX + 1.5f, TopY + 1.5f, CharW, CharH, Thick, Slant, FLinearColor(0.f, 0.f, 0.f, 0.55f));
		DrawMotorsportChar(Canvas, Str[i], CurX, TopY, CharW, CharH, Thick, Slant, Col);
		CurX += CharW + Gap;
	}
}

void ANZHorizonHUD::BeginPlay()
{
	Super::BeginPlay();
	LoadMiniMapRoads();
	TachDialTex = LoadObject<UTexture2D>(nullptr, TEXT("/Game/Textures/HUD/T_HUD_TachDial.T_HUD_TachDial"));
	RadarDiscTex = LoadObject<UTexture2D>(nullptr, TEXT("/Game/Textures/HUD/T_HUD_RadarDisc.T_HUD_RadarDisc"));
	WorldMapTex = LoadObject<UTexture2D>(nullptr, TEXT("/Game/Textures/HUD/T_HUD_WorldMap.T_HUD_WorldMap"));
}

void ANZHorizonHUD::LoadMiniMapRoads()
{
	MiniRoads.Empty();
	const FString RoadsPath = FPaths::ProjectContentDir() / TEXT("NZData/roads_ue5.json");
	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *RoadsPath))
	{
		return;
	}

	TArray<TSharedPtr<FJsonValue>> RootArr;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootArr))
	{
		return;
	}

	for (const TSharedPtr<FJsonValue>& Val : RootArr)
	{
		const TSharedPtr<FJsonObject> Obj = Val->AsObject();
		if (!Obj.IsValid()) continue;
		const FString Kind = Obj->GetStringField(TEXT("kind"));
		// Strictly match the exact 3D paved spline road classes spawned in the world (Highway, Secondary, Tertiary -> 100% 1:1 map-to-world accuracy!)
		if (Kind != TEXT("Highway") && Kind != TEXT("Secondary") && Kind != TEXT("Tertiary")) continue;

		const TArray<TSharedPtr<FJsonValue>>* PtsJson = nullptr;
		if (!Obj->TryGetArrayField(TEXT("points_cm"), PtsJson) || !PtsJson || PtsJson->Num() < 2) continue;

		FNZMiniRoad Road;
		Road.Tier = (Kind == TEXT("Highway") || Kind == TEXT("Secondary")) ? 2 : (Kind == TEXT("Tertiary") ? 1 : 0);
		Road.Bounds = FBox2D(ForceInit);
		const int32 Step = (Road.Tier == 0) ? FMath::Max(1, PtsJson->Num() > 16 ? 5 : 2) : FMath::Max(1, PtsJson->Num() > 40 ? 2 : 1);
		for (int32 i = 0; i < PtsJson->Num(); i += Step)
		{
			const TArray<TSharedPtr<FJsonValue>>& P = (*PtsJson)[i]->AsArray();
			if (P.Num() >= 2)
			{
				const FVector2D Pt(P[0]->AsNumber(), P[1]->AsNumber());
				Road.PointsCm.Add(Pt);
				Road.Bounds += Pt;
			}
		}
		if (PtsJson->Num() >= 2)
		{
			const TArray<TSharedPtr<FJsonValue>>& LastP = PtsJson->Last()->AsArray();
			if (LastP.Num() >= 2)
			{
				const FVector2D Pt(LastP[0]->AsNumber(), LastP[1]->AsNumber());
				if (Road.PointsCm.Num() == 0 || FVector2D::DistSquared(Road.PointsCm.Last(), Pt) > 100.0f)
				{
					Road.PointsCm.Add(Pt);
					Road.Bounds += Pt;
				}
			}
		}
		if (Road.PointsCm.Num() >= 8 && FVector2D::DistSquared(Road.PointsCm[0], Road.PointsCm.Last()) < 1500.0f * 1500.0f)
		{
			Road.bClosedLoop = true;
		}
		if (Road.PointsCm.Num() >= 2)
		{
			MiniRoads.Add(MoveTemp(Road));
		}
	}
}

void ANZHorizonHUD::DrawHUD()
{
	Super::DrawHUD();
	if (!Canvas || !GEngine) return;

	ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(GetOwningPawn());
	ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this));
	if (!Car || !GM || GM->bPhotoModeActive) return;

	UFont* Font = GEngine->GetLargeFont();
	UFont* SmallFont = GEngine->GetSmallFont();
	const float W = Canvas->ClipX;
	const float H = Canvas->ClipY;
	const float S = FMath::Clamp(H / 1080.0f, 0.65f, 1.5f);

	const FNZCarSpec& Spec = Car->GetActiveCarSpec();
	const float SpeedKph = Car->GetSpeedKph();
	const float RPM = Car->GetEngineRPM();
	const int32 Gear = Car->GetCurrentGear();

	// 1. Sleek Top-Center Skill Chain Pill (ONLY while actively driving & chaining!)
	if (GM->ChainPoints > 40.0f && SpeedKph > 25.0f)
	{
		const FString ChainTxt = FString::Printf(TEXT("%s   %.0f  x%.1f"), *GM->ChainLabel, GM->ChainPoints, GM->ChainMultiplier);
		float TW = 0.f, TH = 0.f;
		GetTextSize(ChainTxt, TW, TH, Font, 1.0f * S);
		const float CX = (W - TW) * 0.5f;
		DrawRect(FLinearColor(0.03f, 0.04f, 0.06f, 0.66f), CX - 20.f * S, 32.f * S, TW + 40.f * S, TH + 14.f * S);
		DrawRect(FLinearColor(0.96f, 0.72f, 0.14f, 0.95f), CX - 20.f * S, 32.f * S + TH + 12.f * S, TW + 40.f * S, 2.5f * S);
		DrawText(ChainTxt, FLinearColor(0.98f, 0.96f, 0.90f, 1.0f), CX, 38.f * S, Font, 1.0f * S);
	}

	// =================================================================================================
	// 2. BOTTOM-RIGHT: BESPOKE 2X-SUPERSAMPLED FORZA / GT7 SEGMENTED LED TACHOMETER CLUSTER
	// =================================================================================================
	const float DialSize = 216.f * S;
	const float TachX = W - 138.f * S;
	const float TachY = H - 156.f * S;
	if (TachDialTex)
	{
		DrawTexture(TachDialTex, TachX - DialSize * 0.5f, TachY - DialSize * 0.5f, DialSize, DialSize, 0.f, 0.f, 1.f, 1.f, FLinearColor::White, BLEND_Translucent);
	}
	else
	{
		DrawFilledDisc(Canvas, TachX, TachY, DialSize * 0.45f, 48, FLinearColor(0.02f, 0.025f, 0.035f, 0.74f));
	}

	// Live illuminated segmented LED RPM bars matching T_HUD_TachDial's exact 36-segment track!
	const float MaxRpm = FMath::Max(Spec.RedlineRPM, 1000.f);
	const float RpmFrac = FMath::Clamp(RPM / MaxRpm, 0.0f, 1.0f);
	const int32 TotalSegs = 36;
	const int32 LitSegs = FMath::Clamp(FMath::RoundToInt(RpmFrac * TotalSegs), 1, TotalSegs);
	const float StartDeg = 135.f;
	const float SweepDeg = 250.f;
	const float ScalePx = DialSize / 1024.0f;
	const float SegIn = 368.0f * ScalePx;
	const float SegOut = 412.0f * ScalePx;

	for (int32 i = 0; i < LitSegs; ++i)
	{
		const float A0 = FMath::DegreesToRadians(StartDeg + SweepDeg * (i + 0.14f) / TotalSegs);
		const float A1 = FMath::DegreesToRadians(StartDeg + SweepDeg * (i + 0.86f) / TotalSegs);
		const float F = static_cast<float>(i) / TotalSegs;
		const FLinearColor SegCol = (F >= 0.81f)
			? FLinearColor(1.0f, 0.16f, 0.18f, 1.0f)
			: ((F >= 0.68f) ? FLinearColor(1.0f, 0.78f, 0.18f, 0.98f) : FLinearColor(0.96f, 0.98f, 1.0f, 0.96f));
		DrawFilledQuad(Canvas,
			FVector2D(TachX + FMath::Cos(A0) * SegIn,  TachY + FMath::Sin(A0) * SegIn),
			FVector2D(TachX + FMath::Cos(A0) * SegOut, TachY + FMath::Sin(A0) * SegOut),
			FVector2D(TachX + FMath::Cos(A1) * SegOut, TachY + FMath::Sin(A1) * SegOut),
			FVector2D(TachX + FMath::Cos(A1) * SegIn,  TachY + FMath::Sin(A1) * SegIn),
			SegCol);
	}

	// Custom italic motorsport digital speed readout (crisp geometric digits — ZERO tiny UE5 default font!)
	const FString SpdStr = FString::Printf(TEXT("%d"), FMath::RoundToInt(SpeedKph));
	DrawMotorsportString(Canvas, SpdStr, TachX - 2.f * S, TachY - 26.f * S, 22.f * S, 36.f * S, 4.4f * S, 5.2f * S, FLinearColor(0.98f, 0.99f, 1.0f, 1.0f));

	// Sleek glowing Gear Indicator Numeral centered precisely inside T_HUD_TachDial's custom chamfered gear ring!
	const float GX = TachX + 310.f * (DialSize / 2048.f);
	const float GY = TachY + 595.f * (DialSize / 2048.f);
	const FLinearColor GearCol = (RpmFrac > 0.84f) ? FLinearColor(1.0f, 0.22f, 0.22f, 1.0f) : FLinearColor(0.96f, 0.98f, 1.0f, 1.0f);
	const FString GearStr = (Gear < 0) ? TEXT("R") : (Gear == 0 ? TEXT("N") : FString::FromInt(Gear));
	DrawMotorsportString(Canvas, GearStr, GX - 0.5f * S, GY - 9.5f * S, 11.5f * S, 19.f * S, 2.7f * S, 2.2f * S, GearCol);

	// Clean original motorsport telemetry footer pill right beneath the Tachometer (NO raw box!)
	{
		const float BarW = 224.f * S;
		const float BarH = 21.f * S;
		const float BarX = TachX - BarW * 0.5f - 8.f * S;
		const float BarY = TachY + DialSize * 0.495f + 4.f * S;
		DrawRect(FLinearColor(0.025f, 0.035f, 0.050f, 0.78f), BarX, BarY, BarW, BarH);
		DrawRect(FLinearColor(0.94f, 0.16f, 0.16f, 0.96f), BarX, BarY, 3.5f * S, BarH);
		const FString MarqueTxt = FString::Printf(TEXT("%s %s"), *Spec.Make.ToUpper(), *Spec.Model.ToUpper());
		DrawText(MarqueTxt, FLinearColor(0.95f, 0.97f, 1.0f, 0.96f), BarX + 9.f * S, BarY + 4.f * S, SmallFont, 0.72f * S);
		// Illuminated TCS & ABS motorsport status pills
		DrawRect(FLinearColor(0.14f, 0.62f, 0.92f, 0.28f), BarX + 154.f * S, BarY + 3.5f * S, 28.f * S, 14.f * S);
		DrawText(TEXT("TCS"), FLinearColor(0.76f, 0.92f, 1.0f, 0.95f), BarX + 157.f * S, BarY + 4.5f * S, SmallFont, 0.68f * S);
		DrawRect(FLinearColor(0.14f, 0.62f, 0.92f, 0.28f), BarX + 187.f * S, BarY + 3.5f * S, 28.f * S, 14.f * S);
		DrawText(TEXT("ABS"), FLinearColor(0.76f, 0.92f, 1.0f, 0.95f), BarX + 190.f * S, BarY + 4.5f * S, SmallFont, 0.68f * S);
	}

	// =================================================================================================
	// 3. BOTTOM-LEFT: FORZA HORIZON 5 CARTOGRAPHIC TOPOGRAPHIC GPS MINIMAP (LIVE HEADING-UP!)
	// =================================================================================================
	const float MapW = 276.f * S;
	const float MapH = 166.f * S;
	const float FootH = 26.f * S;
	const float MapLeft = 34.f * S;
	const float MapTop = H - 30.f * S - FootH - MapH;
	const float MapCX = MapLeft + MapW * 0.5f;
	const float MapCY = MapTop + MapH * 0.5f;

	// Soft ambient drop-shadow behind frameless frosted GPS map (ZERO clunky raw border box!)
	DrawRect(FLinearColor(0.01f, 0.015f, 0.024f, 0.46f), MapLeft - 3.f * S, MapTop - 3.f * S, MapW + 6.f * S, MapH + FootH + 6.f * S);

	const FVector CarLoc = Car->GetActorLocation();
	const FVector2D CarXY(CarLoc.X, CarLoc.Y);
	const FVector Fwd3 = Car->GetActorForwardVector();
	const FVector2D Fwd2D = FVector2D(Fwd3.X, Fwd3.Y).GetSafeNormal();
	const FVector2D Right2D(-Fwd2D.Y, Fwd2D.X);

	// Map exact 1:1 world coordinates (18,893.85m x 12,245.14m centered at 0,0) into T_HUD_WorldMap UV [0..1]
	if (WorldMapTex && WorldMapTex->GetResource())
	{
		constexpr float WorldSpanX = 1889385.12f;
		constexpr float WorldSpanY = 1224514.37f;
		constexpr float HalfSpanX = WorldSpanX * 0.5f;
		constexpr float HalfSpanY = WorldSpanY * 0.5f;
		// Zoom radius: 920m horizontal span x 553m vertical span (crisp road/lake/building detail!)
		const float HalfViewXCm = 52000.0f;
		const float HalfViewYCm = HalfViewXCm * (MapH / MapW);
		// Shift look-ahead slightly forward so player sees more road ahead (classic Forza Horizon GPS framing!)
		const FVector2D ViewCenter = CarXY + Fwd2D * (HalfViewYCm * 0.16f);

		auto WorldToUV = [&](const FVector2D& WPt) -> FVector2D
		{
			return FVector2D(
				FMath::Clamp((WPt.X + HalfSpanX) / WorldSpanX, 0.0f, 1.0f),
				FMath::Clamp((WPt.Y + HalfSpanY) / WorldSpanY, 0.0f, 1.0f));
		};
		const FVector2D WTL = ViewCenter - Right2D * HalfViewXCm + Fwd2D * HalfViewYCm;
		const FVector2D WTR = ViewCenter + Right2D * HalfViewXCm + Fwd2D * HalfViewYCm;
		const FVector2D WBR = ViewCenter + Right2D * HalfViewXCm - Fwd2D * HalfViewYCm;
		const FVector2D WBL = ViewCenter - Right2D * HalfViewXCm - Fwd2D * HalfViewYCm;

		TArray<FCanvasUVTri> MapTris;
		MapTris.SetNum(2);
		const FLinearColor MapTint(0.95f, 0.97f, 1.0f, 0.94f);
		MapTris[0].V0_Pos = FVector2D(MapLeft, MapTop);
		MapTris[0].V1_Pos = FVector2D(MapLeft + MapW, MapTop);
		MapTris[0].V2_Pos = FVector2D(MapLeft + MapW, MapTop + MapH);
		MapTris[0].V0_UV = WorldToUV(WTL); MapTris[0].V1_UV = WorldToUV(WTR); MapTris[0].V2_UV = WorldToUV(WBR);
		MapTris[1].V0_Pos = FVector2D(MapLeft, MapTop);
		MapTris[1].V1_Pos = FVector2D(MapLeft + MapW, MapTop + MapH);
		MapTris[1].V2_Pos = FVector2D(MapLeft, MapTop + MapH);
		MapTris[1].V0_UV = WorldToUV(WTL); MapTris[1].V1_UV = WorldToUV(WBR); MapTris[1].V2_UV = WorldToUV(WBL);
		for (FCanvasUVTri& T : MapTris) { T.V0_Color = T.V1_Color = T.V2_Color = MapTint; }
		FCanvasTriangleItem MapItem(MapTris, WorldMapTex->GetResource());
		MapItem.BlendMode = SE_BLEND_Translucent;
		Canvas->DrawItem(MapItem);
	}
	else
	{
		DrawRect(FLinearColor(0.05f, 0.07f, 0.10f, 0.86f), MapLeft, MapTop, MapW, MapH);
	}

	// Draw 100% razor-sharp native 1080p VECTOR roads on top of smooth topographic+water GPS basemap (ZERO stair-stepped raster roads!)
	{
		const float HalfViewXCm = 52000.0f;
		const float HalfViewYCm = HalfViewXCm * (MapH / MapW);
		const FVector2D ViewCenter = CarXY + Fwd2D * (HalfViewYCm * 0.16f);
		const float CmToPxX = (MapW * 0.5f) / HalfViewXCm;
		const float CmToPxY = (MapH * 0.5f) / HalfViewYCm;
		const float RMinX = MapLeft + 1.5f * S, RMaxX = MapLeft + MapW - 1.5f * S;
		const float RMinY = MapTop + 1.5f * S,  RMaxY = MapTop + MapH - 1.5f * S;
		const FBox2D ViewBox(ViewCenter - FVector2D(HalfViewXCm * 1.45f), ViewCenter + FVector2D(HalfViewXCm * 1.45f));

		auto WorldToRect = [&](const FVector2D& Pt) -> FVector2D
		{
			const FVector2D Delta = Pt - ViewCenter;
			return FVector2D(MapCX + FVector2D::DotProduct(Delta, Right2D) * CmToPxX,
			                 MapCY - FVector2D::DotProduct(Delta, Fwd2D) * CmToPxY);
		};
		auto ClipToRect = [&](FVector2D& A, FVector2D& B) -> bool
		{
			auto OutCode = [&](const FVector2D& P) -> int32
			{
				int32 C = 0;
				if (P.X < RMinX) C |= 1; else if (P.X > RMaxX) C |= 2;
				if (P.Y < RMinY) C |= 4; else if (P.Y > RMaxY) C |= 8;
				return C;
			};
			int32 C0 = OutCode(A), C1 = OutCode(B);
			for (int32 Iter = 0; Iter < 8; ++Iter)
			{
				if ((C0 | C1) == 0) return true;
				if ((C0 & C1) != 0) return false;
				const int32 COut = C0 ? C0 : C1;
				FVector2D P;
				if (COut & 8)      { P.X = A.X + (B.X - A.X) * (RMaxY - A.Y) / (B.Y - A.Y); P.Y = RMaxY; }
				else if (COut & 4) { P.X = A.X + (B.X - A.X) * (RMinY - A.Y) / (B.Y - A.Y); P.Y = RMinY; }
				else if (COut & 2) { P.Y = A.Y + (B.Y - A.Y) * (RMaxX - A.X) / (B.X - A.X); P.X = RMaxX; }
				else               { P.Y = A.Y + (B.Y - A.Y) * (RMinX - A.X) / (B.X - A.X); P.X = RMinX; }
				if (COut == C0) { A = P; C0 = OutCode(A); } else { B = P; C1 = OutCode(B); }
			}
			return false;
		};
		auto DrawRoadStroke = [&](const FNZMiniRoad& Road, float WidthPx, const FLinearColor& Col)
		{
			const int32 N = Road.PointsCm.Num();
			for (int32 i = 0; i + 1 < N; ++i)
			{
				FVector2D A = WorldToRect(Road.PointsCm[i]);
				FVector2D B = WorldToRect(Road.PointsCm[i + 1]);
				if (ClipToRect(A, B)) DrawThickSegment(Canvas, A, B, WidthPx, Col);
			}
			if (Road.bClosedLoop && N >= 3)
			{
				FVector2D A = WorldToRect(Road.PointsCm.Last());
				FVector2D B = WorldToRect(Road.PointsCm[0]);
				if (ClipToRect(A, B)) DrawThickSegment(Canvas, A, B, WidthPx, Col);
			}
		};
		// Pass 0: Subtle local residential street grid (draws beneath arterials & highways)
		for (const FNZMiniRoad& Road : MiniRoads)
		{
			if (Road.Tier != 0 || !Road.Bounds.Intersect(ViewBox)) continue;
			DrawRoadStroke(Road, 2.8f * S, FLinearColor(0.02f, 0.028f, 0.04f, 0.56f));
			DrawRoadStroke(Road, 1.5f * S, FLinearColor(0.70f, 0.76f, 0.82f, 0.64f));
		}
		// Pass 1: Dark charcoal casing for Tertiary + State Highways
		for (const FNZMiniRoad& Road : MiniRoads)
		{
			if (Road.Tier == 0 || !Road.Bounds.Intersect(ViewBox)) continue;
			const float WCase = (Road.Tier == 2 ? 7.0f : 4.2f) * S;
			DrawRoadStroke(Road, WCase, FLinearColor(0.02f, 0.028f, 0.04f, 0.88f));
		}
		// Pass 2: Crisp warm-amber State Highways & clean ivory local arterials
		for (const FNZMiniRoad& Road : MiniRoads)
		{
			if (Road.Tier == 0 || !Road.Bounds.Intersect(ViewBox)) continue;
			const float WFill = (Road.Tier == 2 ? 4.4f : 2.3f) * S;
			const FLinearColor FCol = (Road.Tier == 2)
				? FLinearColor(0.95f, 0.74f, 0.28f, 0.96f)
				: FLinearColor(0.84f, 0.88f, 0.92f, 0.88f);
			DrawRoadStroke(Road, WFill, FCol);
		}
	}

	// Sleek 4x-supersampled frosted glass GPS bezel overlay (replaces raw flat border!)
	if (RadarDiscTex)
	{
		DrawTexture(RadarDiscTex, MapLeft - 6.f * S, MapTop - 6.f * S, MapW + 12.f * S, MapH + 12.f * S, 0.f, 0.f, 1.f, 1.f, FLinearColor::White, BLEND_Translucent);
	}
	else
	{
		DrawRect(FLinearColor(0.92f, 0.96f, 1.0f, 0.22f), MapLeft, MapTop, MapW, 1.f * S);
	}

	// Player GPS chevron positioned cleanly slightly below center (look-ahead offset) with subtle glow
	const float PlyX = MapCX;
	const float PlyY = MapCY + MapH * 0.08f;
	DrawFilledDisc(Canvas, PlyX, PlyY, 13.f * S, 24, FLinearColor(0.05f, 0.62f, 0.95f, 0.24f));
	DrawFilledTri(Canvas, FVector2D(PlyX, PlyY - 11.5f * S), FVector2D(PlyX - 8.5f * S, PlyY + 8.5f * S), FVector2D(PlyX, PlyY + 4.0f * S), FLinearColor(0.01f, 0.015f, 0.025f, 0.92f));
	DrawFilledTri(Canvas, FVector2D(PlyX, PlyY - 11.5f * S), FVector2D(PlyX, PlyY + 4.0f * S), FVector2D(PlyX + 8.5f * S, PlyY + 8.5f * S), FLinearColor(0.01f, 0.015f, 0.025f, 0.92f));
	DrawFilledTri(Canvas, FVector2D(PlyX, PlyY - 9.0f * S), FVector2D(PlyX - 6.2f * S, PlyY + 6.4f * S), FVector2D(PlyX, PlyY + 2.8f * S), FLinearColor(1.0f, 0.98f, 0.96f, 1.0f));
	DrawFilledTri(Canvas, FVector2D(PlyX, PlyY - 9.0f * S), FVector2D(PlyX, PlyY + 2.8f * S), FVector2D(PlyX + 6.2f * S, PlyY + 6.4f * S), FLinearColor(0.84f, 0.90f, 0.98f, 1.0f));

	// Sleek North Compass Pill in top-right corner of GPS frame
	{
		const float CXN = MapLeft + MapW - 18.f * S;
		const float CYN = MapTop + 18.f * S;
		DrawFilledDisc(Canvas, CXN, CYN, 11.f * S, 20, FLinearColor(0.04f, 0.05f, 0.08f, 0.86f));
		const float NorthRad = FMath::DegreesToRadians(-Car->GetActorRotation().Yaw - 90.0f);
		DrawThickSegment(Canvas, FVector2D(CXN, CYN), FVector2D(CXN + FMath::Cos(NorthRad) * 8.f * S, CYN + FMath::Sin(NorthRad) * 8.f * S), 2.4f * S, FLinearColor(0.95f, 0.24f, 0.22f, 1.0f));
		DrawText(TEXT("N"), FLinearColor(0.96f, 0.97f, 1.0f, 0.95f), CXN - 4.f * S, CYN - 6.f * S, SmallFont, 0.72f * S);
	}

	// Bottom GPS Region / Highway Footer Strip + Real NZ Speed Limit Badge
	{
		const float FootY = MapTop + MapH;
		DrawRect(FLinearColor(0.03f, 0.04f, 0.06f, 0.92f), MapLeft, FootY, MapW, FootH);
		DrawRect(FLinearColor(0.95f, 0.74f, 0.20f, 0.90f), MapLeft, FootY, 3.5f * S, FootH);
		FString RegionName = TEXT("WAKATIPU BASIN  ·  SH6");
		int32 LimitKph = 100;
		if (FVector2D::Distance(CarXY, FVector2D(-845000.f, 425000.f)) < 115000.f) { RegionName = TEXT("QUEENSTOWN HILL  ·  SH6A"); LimitKph = 50; }
		else if (FVector2D::Distance(CarXY, FVector2D(522000.f, -552000.f)) < 95000.f) { RegionName = TEXT("ARROWTOWN VILLAGE"); LimitKph = 50; }
		else if (FVector2D::Distance(CarXY, FVector2D(-304000.f, 400000.f)) < 38000.f) { RegionName = TEXT("KAWARAU FALLS BRIDGE"); LimitKph = 70; }
		else if (FVector2D::Distance(CarXY, FVector2D(-295000.f, 255000.f)) < 85000.f) { RegionName = TEXT("FRANKTON  ·  SH6A"); LimitKph = 60; }
		else if (FVector2D::Distance(CarXY, FVector2D(656000.f, -127000.f)) < 120000.f) { RegionName = TEXT("CROWN RANGE RD"); LimitKph = 100; }
		else if (CarXY.X < -420000.f && CarXY.Y > 250000.f) { RegionName = TEXT("FRANKTON RD  ·  LAKE WAKATIPU"); LimitKph = 80; }
		DrawText(RegionName, FLinearColor(0.92f, 0.95f, 0.98f, 0.96f), MapLeft + 11.f * S, FootY + 7.f * S, SmallFont, 0.84f * S);

		// Authentic Red-Ring NZ Speed Limit Sign on right end of footer
		const float SLX = MapLeft + MapW - 15.f * S;
		const float SLY = FootY + FootH * 0.5f;
		DrawFilledDisc(Canvas, SLX, SLY, 11.2f * S, 24, FLinearColor(0.86f, 0.10f, 0.12f, 1.0f));
		DrawFilledDisc(Canvas, SLX, SLY, 8.6f * S, 24, FLinearColor(0.96f, 0.97f, 0.98f, 1.0f));
		const FString LimStr = FString::FromInt(LimitKph);
		const float OffX = (LimitKph >= 100) ? 7.8f : 5.4f;
		DrawText(LimStr, FLinearColor(0.05f, 0.06f, 0.08f, 1.0f), SLX - OffX * S, SLY - 5.8f * S, SmallFont, 0.72f * S);
	}

	// 4. Optional Interactive Garage (G) & Fast Travel (M) Overlays
	if (GM->bGarageOpen)
	{
		const float PX = 42.f * S, PY = 92.f * S, PW = 390.f * S, PH = 270.f * S;
		DrawRect(FLinearColor(0.03f, 0.04f, 0.06f, 0.88f), PX, PY, PW, PH);
		DrawText(TEXT("GARAGE   ([ / ] SWAP  |  C PAINT)"), FLinearColor(0.96f, 0.98f, 1.0f, 1.0f), PX + 16.f * S, PY + 14.f * S, SmallFont, 1.0f * S);
		const TArray<FNZCarSpec>& AllCars = FNZCarCatalog::GetAllCars();
		for (int32 i = 0; i < AllCars.Num(); ++i)
		{
			const bool bSel = (i == Car->ActiveCarIndex);
			const TCHAR* Prefix = bSel ? TEXT(">") : TEXT(" ");
			const FLinearColor Col = bSel ? FLinearColor(1.0f, 0.86f, 0.32f, 1.0f) : FLinearColor(0.85f, 0.90f, 0.95f, 0.85f);
			const FString Row = FString::Printf(TEXT("%s %s  (PI %d | %.0f HP)"), Prefix, *AllCars[i].DisplayName(), AllCars[i].PIRating, AllCars[i].Horsepower);
			DrawText(Row, Col, PX + 16.f * S, PY + (44.f + i * 24.f) * S, SmallFont, 0.95f * S);
		}
	}
	else if (GM->bFastTravelOpen)
	{
		const float PX = 42.f * S, PY = 92.f * S, PW = 420.f * S, PH = 260.f * S;
		DrawRect(FLinearColor(0.03f, 0.04f, 0.06f, 0.88f), PX, PY, PW, PH);
		DrawText(TEXT("FAST TRAVEL   (M: CLOSE)"), FLinearColor(0.96f, 0.98f, 1.0f, 1.0f), PX + 16.f * S, PY + 14.f * S, SmallFont, 1.0f * S);
		for (int32 i = 0; i < GM->SpawnSpots.Num(); ++i)
		{
			const FString Row = FString::Printf(TEXT("[%d]  %s"), i + 1, *GM->SpawnSpots[i].Name);
			DrawText(Row, FLinearColor(0.90f, 0.94f, 0.98f, 0.90f), PX + 16.f * S, PY + (44.f + i * 26.f) * S, SmallFont, 0.95f * S);
		}
	}
}
