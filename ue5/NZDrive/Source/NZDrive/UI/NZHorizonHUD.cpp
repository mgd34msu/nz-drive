#include "UI/NZHorizonHUD.h"
#include "Vehicles/NZChaosVehiclePawn.h"
#include "Vehicles/NZVehicleData.h"
#include "Gameplay/NZHorizonGameMode.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Engine/Texture2D.h"
#include "Engine/Font.h"
#include "EngineFontServices.h"
#include "Fonts/FontMeasure.h"
#include "CanvasItem.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

// =====================================================================================================
// Design tokens. Colours are sRGB hex, converted to linear for the canvas.
// =====================================================================================================
namespace NZHud
{
	static FLinearColor Hex(uint32 RGB, float A = 1.f)
	{
		FLinearColor C(FColor((RGB >> 16) & 0xFF, (RGB >> 8) & 0xFF, RGB & 0xFF, 255));
		C.A = A;
		return C;
	}
	static const uint32 White = 0xF3F6F7;  // primary type and strokes
	static const uint32 Ink = 0x0A0F12;    // shadows
	static const uint32 Glass = 0x0B1216;  // circle fill
	static const uint32 Jade = 0x3FD9AE;   // single accent (pounamu)
	static const uint32 Red = 0xFF3B3B;    // redline
	static const uint32 SignRed = 0xD8202A;
	static const uint32 ShieldRed = 0xC8252D;

	// Layout at 1920x1080, scaled by S.
	static constexpr float CircleR = 132.f;    // both circles (264 px across at 1080p)
	static constexpr float MarginX = 52.f;     // from the 16:9 safe area's side edges
	static constexpr float MarginBottom = 44.f;
	static constexpr float RimWidth = 1.5f;    // the one stroke weight
	static constexpr float Feather = 1.0f;     // AA feather in pixels

	// Map texture mapping, overwritten by Content/HUD/hud_map.json if present.
	static float MapHalfX = 944692.56f;
	static float MapHalfY = 612257.18f;

	struct FLocality { const TCHAR* Name; float X, Y, R; };
	static const FLocality Localities[] = {
		{ TEXT("Queenstown"),        -870000.f,  430000.f, 110000.f },
		{ TEXT("Frankton"),          -300000.f,  280000.f,  90000.f },
		{ TEXT("Arrowtown"),          515000.f, -555000.f,  90000.f },
		{ TEXT("Lake Hayes"),         300000.f, -120000.f, 120000.f },
		{ TEXT("Arthurs Point"),     -780000.f,  -20000.f,  80000.f },
		{ TEXT("Kelvin Heights"),    -420000.f,  470000.f,  80000.f },
		{ TEXT("Lake Hayes Estate"),  135000.f,  155000.f,  85000.f },
		{ TEXT("Shotover Country"),    20000.f,  200000.f,  70000.f },
		{ TEXT("Crown Range"),        680000.f, -150000.f, 260000.f },
	};
}
using namespace NZHud;

// =====================================================================================================
// Setup
// =====================================================================================================
void ANZHorizonHUD::BeginPlay()
{
	Super::BeginPlay();
	FontDir = FPaths::ConvertRelativePathToFull(FPaths::ProjectContentDir() / TEXT("HUD/Fonts"));
	MapTex = LoadObject<UTexture2D>(nullptr, TEXT("/Game/HUD/T_HUDMap_Base.T_HUDMap_Base"));

	FString MetaText;
	if (FFileHelper::LoadFileToString(MetaText, *(FPaths::ProjectContentDir() / TEXT("HUD/hud_map.json"))))
	{
		TSharedPtr<FJsonObject> Meta;
		if (FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(MetaText), Meta) && Meta.IsValid())
		{
			MapHalfX = Meta->GetNumberField(TEXT("half_x_cm"));
			MapHalfY = Meta->GetNumberField(TEXT("half_y_cm"));
		}
	}
	LoadRoads();
}

void ANZHorizonHUD::LoadRoads()
{
	Roads.Empty();
	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *(FPaths::ProjectContentDir() / TEXT("NZData/roads_engineered.json"))))
	{
		return;
	}
	TSharedPtr<FJsonObject> Root;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(JsonText), Root) || !Root.IsValid())
	{
		return;
	}
	const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
	if (!Root->TryGetArrayField(TEXT("roads"), Arr) || !Arr)
	{
		return;
	}
	for (const TSharedPtr<FJsonValue>& Val : *Arr)
	{
		const TSharedPtr<FJsonObject> Obj = Val->AsObject();
		if (!Obj.IsValid()) continue;
		const TArray<TSharedPtr<FJsonValue>>* Pts = nullptr;
		if (!Obj->TryGetArrayField(TEXT("points_cm"), Pts) || !Pts || Pts->Num() < 2) continue;
		FNZHudRoad Road;
		Road.Name = Obj->GetStringField(TEXT("name"));
		Obj->TryGetStringField(TEXT("ref_code"), Road.Ref);
		Road.SpeedLimitKph = static_cast<int32>(Obj->GetNumberField(TEXT("speed_limit_kph")));
		Obj->TryGetBoolField(TEXT("closed_loop"), Road.bClosedLoop);
		for (const TSharedPtr<FJsonValue>& P : *Pts)
		{
			const TArray<TSharedPtr<FJsonValue>>& XY = P->AsArray();
			if (XY.Num() >= 2)
			{
				const FVector2D Pt(XY[0]->AsNumber(), XY[1]->AsNumber());
				Road.PointsCm.Add(Pt);
				Road.Bounds += Pt;
			}
		}
		Road.Bounds = Road.Bounds.ExpandBy(4000.0);
		Roads.Add(MoveTemp(Road));
	}
}

void ANZHorizonHUD::UpdateLocation(const FVector2D& CarXY)
{
	auto DistSqToRoad = [&](const FNZHudRoad& Road) -> double
	{
		double Best = TNumericLimits<double>::Max();
		const int32 N = Road.PointsCm.Num();
		const int32 Segs = Road.bClosedLoop ? N : N - 1;
		for (int32 i = 0; i < Segs; ++i)
		{
			const FVector2D& A = Road.PointsCm[i];
			const FVector2D& B = Road.PointsCm[(i + 1) % N];
			const FVector2D AB = B - A;
			const double L = AB.SizeSquared();
			const double T = L < 1.0 ? 0.0 : FMath::Clamp(FVector2D::DotProduct(CarXY - A, AB) / L, 0.0, 1.0);
			Best = FMath::Min(Best, FVector2D::DistSquared(CarXY, A + AB * T));
		}
		return Best;
	};

	int32 BestIdx = INDEX_NONE;
	double BestD = 3000.0 * 3000.0; // within 30 m of a road centreline
	for (int32 i = 0; i < Roads.Num(); ++i)
	{
		if (!Roads[i].Bounds.IsInside(CarXY)) continue;
		const double D = DistSqToRoad(Roads[i]);
		if (D < BestD) { BestD = D; BestIdx = i; }
	}
	// keep the current road through junctions unless another is clearly closer
	if (CurrentRoad != INDEX_NONE && BestIdx != CurrentRoad && Roads.IsValidIndex(CurrentRoad))
	{
		const double DCur = DistSqToRoad(Roads[CurrentRoad]);
		if (DCur < 900.0 * 900.0 && DCur < BestD + 400.0 * 400.0) BestIdx = CurrentRoad;
	}
	CurrentRoad = BestIdx;

	CurrentLocality = TEXT("Wakatipu Basin");
	for (const FLocality& L : Localities)
	{
		if (FVector2D::DistSquared(CarXY, FVector2D(L.X, L.Y)) < L.R * L.R)
		{
			CurrentLocality = L.Name;
			break;
		}
	}
}

// =====================================================================================================
// Type
// =====================================================================================================
FSlateFontInfo ANZHorizonHUD::MakeFont(EFace Face, float PixelSize) const
{
	const int32 Idx = static_cast<int32>(Face);
	if (!FaceFonts.IsValidIndex(Idx) || !FaceFonts[Idx])
	{
		static const TCHAR* Files[4] = { TEXT("BarlowHUD-Medium.ttf"), TEXT("BarlowHUD-SemiBold.ttf"),
			TEXT("BarlowHUDSemiCondensed-Medium.ttf"), TEXT("BarlowHUDSemiCondensed-SemiBold.ttf") };
		ANZHorizonHUD* Self = const_cast<ANZHorizonHUD*>(this);
		Self->FaceFonts.SetNum(4);
		// Canvas text needs a UFont; a transient runtime-cache font wraps the bundled TTF.
		UFont* F = NewObject<UFont>(Self, NAME_None, RF_Transient);
		F->FontCacheType = EFontCacheType::Runtime;
		F->LegacyFontSize = 16;
		F->GetMutableInternalCompositeFont() = FCompositeFont(FName(Files[Idx]), FontDir / Files[Idx], EFontHinting::Default, EFontLoadingPolicy::LazyLoad);
		Self->FaceFonts[Idx] = F;
	}
	// Slate sizes are points at 96 DPI; convert so the em is exactly PixelSize pixels.
	return FSlateFontInfo(FaceFonts[Idx], PixelSize * 0.75f);
}

float ANZHorizonHUD::MeasureText(const FString& Text, const FSlateFontInfo& Font, float Tracking) const
{
	TSharedPtr<FSlateFontMeasure> Measure = FEngineFontServices::Get().GetFontMeasure();
	if (!Measure.IsValid() || Text.IsEmpty()) return 0.f;
	return Measure->Measure(Text, Font, 1.0f).X + Tracking * FMath::Max(0, Text.Len() - 1);
}

float ANZHorizonHUD::DrawTextAt(const FString& Text, float X, float BaselineY, EFace Face, float PixelSize, const FLinearColor& Color,
	EAlign Align, float Tracking, bool bShadow)
{
	if (!Canvas || Text.IsEmpty()) return 0.f;
	const FSlateFontInfo Font = MakeFont(Face, PixelSize);
	TSharedPtr<FSlateFontMeasure> Measure = FEngineFontServices::Get().GetFontMeasure();
	if (!Measure.IsValid()) return 0.f;
	const float Track = FMath::RoundToFloat(Tracking);
	const float Width = MeasureText(Text, Font, Track);
	if (Align == EAlign::Center) X -= Width * 0.5f;
	else if (Align == EAlign::Right) X -= Width;
	const float MaxH = Measure->GetMaxCharacterHeight(Font, 1.0f);
	const float Descender = Measure->GetBaseline(Font, 1.0f); // negative
	const float Top = BaselineY - (MaxH + Descender);
	// whole-pixel origin: glyph advances are integral, so every glyph lands on the pixel grid
	FCanvasTextItem Item(FVector2D(FMath::RoundToFloat(X), FMath::RoundToFloat(Top)), FText::FromString(Text), Font, Color);
	Item.HorizSpacingAdjust = Track;
	if (bShadow)
	{
		Item.EnableShadow(Hex(Ink, 0.55f * Color.A), FVector2D(0.f, FMath::Max(1.f, FMath::RoundToFloat(S))));
	}
	Canvas->DrawItem(Item);
	return Width;
}

// =====================================================================================================
// Anti-aliased primitives
// =====================================================================================================
namespace
{
	FCanvasUVTri MakeTri(const FVector2D& A, const FVector2D& B, const FVector2D& C, const FLinearColor& CA, const FLinearColor& CB, const FLinearColor& CC)
	{
		FCanvasUVTri T;
		T.V0_Pos = A; T.V1_Pos = B; T.V2_Pos = C;
		T.V0_UV = T.V1_UV = T.V2_UV = FVector2D(0.5f, 0.5f);
		T.V0_Color = CA; T.V1_Color = CB; T.V2_Color = CC;
		return T;
	}
	void Flush(UCanvas* Canvas, TArray<FCanvasUVTri>& Tris)
	{
		if (Canvas && Tris.Num() > 0)
		{
			FCanvasTriangleItem Item(Tris, GWhiteTexture);
			Item.BlendMode = SE_BLEND_Translucent;
			Canvas->DrawItem(Item);
		}
		Tris.Reset();
	}
	FVector2D Polar(float CX, float CY, float R, float DegCW)
	{
		const float A = FMath::DegreesToRadians(DegCW);
		return FVector2D(CX + FMath::Sin(A) * R, CY - FMath::Cos(A) * R);
	}
	FLinearColor WithA(FLinearColor C, float A) { C.A *= A; return C; }
}

void ANZHorizonHUD::DrawBand(float CX, float CY, float R0, float R1, float A0, float A1, const FLinearColor& Color, bool bFeatherInner, bool bFeatherOuter, bool bFeatherEnds)
{
	const float F = Feather;
	const bool bFull = FMath::Abs(A1 - A0) >= 359.9f;
	// radial stations (radius, alpha)
	TArray<TPair<float, float>, TInlineAllocator<4>> Rad;
	if (R0 > 0.5f)
	{
		if (bFeatherInner) { Rad.Emplace(FMath::Max(0.f, R0 - F * 0.5f), 0.f); Rad.Emplace(R0 + F * 0.5f, 1.f); }
		else Rad.Emplace(R0, 1.f);
	}
	else
	{
		Rad.Emplace(0.f, 1.f);
	}
	if (bFeatherOuter) { Rad.Emplace(R1 - F * 0.5f, 1.f); Rad.Emplace(R1 + F * 0.5f, 0.f); }
	else Rad.Emplace(R1, 1.f);

	// angular stations (degrees, alpha)
	const float Span = A1 - A0;
	const int32 Segs = FMath::Clamp(FMath::CeilToInt(FMath::Abs(Span) / 360.f * 2.f * PI * R1 / 3.0f), 6, 240);
	TArray<TPair<float, float>, TInlineAllocator<256>> Ang;
	const bool bEnds = bFeatherEnds && !bFull;
	const float FA = FMath::RadiansToDegrees(F * 0.5f / FMath::Max(1.f, (R0 + R1) * 0.5f)) * FMath::Sign(Span);
	if (bEnds) Ang.Emplace(A0 - FA, 0.f);
	for (int32 i = 0; i <= Segs; ++i)
	{
		float A = A0 + Span * i / Segs;
		if (bEnds && i == 0) A = A0 + FA;
		if (bEnds && i == Segs) A = A1 - FA;
		Ang.Emplace(A, 1.f);
	}
	if (bEnds) Ang.Emplace(A1 + FA, 0.f);

	TArray<FCanvasUVTri> Tris;
	Tris.Reserve((Ang.Num() - 1) * (Rad.Num() - 1) * 2);
	for (int32 a = 0; a + 1 < Ang.Num(); ++a)
	{
		for (int32 r = 0; r + 1 < Rad.Num(); ++r)
		{
			const FVector2D P00 = Polar(CX, CY, Rad[r].Key, Ang[a].Key);
			const FVector2D P01 = Polar(CX, CY, Rad[r + 1].Key, Ang[a].Key);
			const FVector2D P10 = Polar(CX, CY, Rad[r].Key, Ang[a + 1].Key);
			const FVector2D P11 = Polar(CX, CY, Rad[r + 1].Key, Ang[a + 1].Key);
			const FLinearColor C00 = WithA(Color, Rad[r].Value * Ang[a].Value);
			const FLinearColor C01 = WithA(Color, Rad[r + 1].Value * Ang[a].Value);
			const FLinearColor C10 = WithA(Color, Rad[r].Value * Ang[a + 1].Value);
			const FLinearColor C11 = WithA(Color, Rad[r + 1].Value * Ang[a + 1].Value);
			Tris.Add(MakeTri(P00, P01, P11, C00, C01, C11));
			Tris.Add(MakeTri(P00, P11, P10, C00, C11, C10));
		}
	}
	Flush(Canvas, Tris);
}

void ANZHorizonHUD::DrawRadialGradient(float CX, float CY, float R0, float R1, const FLinearColor& C0, const FLinearColor& C1)
{
	const int32 Segs = FMath::Clamp(FMath::CeilToInt(2.f * PI * R1 / 4.f), 24, 240);
	TArray<FCanvasUVTri> Tris;
	for (int32 i = 0; i < Segs; ++i)
	{
		const float A = 360.f * i / Segs, B = 360.f * (i + 1) / Segs;
		const FVector2D I0 = Polar(CX, CY, R0, A), I1 = Polar(CX, CY, R0, B);
		const FVector2D O0 = Polar(CX, CY, R1, A), O1 = Polar(CX, CY, R1, B);
		Tris.Add(MakeTri(I0, O0, O1, C0, C1, C1));
		Tris.Add(MakeTri(I0, O1, I1, C0, C1, C0));
	}
	Flush(Canvas, Tris);
}

void ANZHorizonHUD::DrawPolygonAA(const TArray<FVector2D>& Pts, const FLinearColor& Color, bool /*bConvex*/)
{
	const int32 N = Pts.Num();
	if (N < 3) return;
	double Area = 0.0;
	for (int32 i = 0; i < N; ++i) Area += FVector2D::CrossProduct(Pts[i], Pts[(i + 1) % N]);
	const float Wind = Area > 0.0 ? 1.f : -1.f; // screen space (y down)
	TArray<FCanvasUVTri> Tris;
	// fill: fan from the first vertex (callers give shapes star-shaped from Pts[0])
	for (int32 i = 1; i + 1 < N; ++i) Tris.Add(MakeTri(Pts[0], Pts[i], Pts[i + 1], Color, Color, Color));
	// outward feather per edge
	const FLinearColor C0 = WithA(Color, 0.f);
	for (int32 i = 0; i < N; ++i)
	{
		const FVector2D A = Pts[i], B = Pts[(i + 1) % N];
		const FVector2D D = (B - A).GetSafeNormal();
		const FVector2D Out = FVector2D(D.Y, -D.X) * Wind * Feather;
		Tris.Add(MakeTri(A, B, B + Out, Color, Color, C0));
		Tris.Add(MakeTri(A, B + Out, A + Out, Color, C0, C0));
	}
	Flush(Canvas, Tris);
}

namespace
{
	// Rounded-rect outline as (point, outward normal) pairs, clockwise in screen space.
	void RoundedRectOutline(float X, float Y, float W, float H, float Radius, TArray<FVector2D>& P, TArray<FVector2D>& Nrm)
	{
		Radius = FMath::Min(Radius, FMath::Min(W, H) * 0.5f);
		const FVector2D Centers[4] = { {X + W - Radius, Y + Radius}, {X + W - Radius, Y + H - Radius}, {X + Radius, Y + H - Radius}, {X + Radius, Y + Radius} };
		const float StartDeg[4] = { 0.f, 90.f, 180.f, 270.f }; // clockwise from 12 o'clock
		const int32 Steps = 8;
		for (int32 c = 0; c < 4; ++c)
		{
			for (int32 s = 0; s <= Steps; ++s)
			{
				const float A = FMath::DegreesToRadians(StartDeg[c] + 90.f * s / Steps);
				const FVector2D Dir(FMath::Sin(A), -FMath::Cos(A));
				P.Add(Centers[c] + Dir * Radius);
				Nrm.Add(Dir);
			}
		}
	}
}

void ANZHorizonHUD::DrawRoundedRect(float X, float Y, float W, float H, float Radius, const FLinearColor& Fill, float FeatherPx)
{
	const float Fe = FeatherPx > 0.f ? FeatherPx : Feather;
	TArray<FVector2D> P, Nrm;
	RoundedRectOutline(X, Y, W, H, Radius, P, Nrm);
	const FVector2D C(X + W * 0.5f, Y + H * 0.5f);
	const FLinearColor C0 = WithA(Fill, 0.f);
	TArray<FCanvasUVTri> Tris;
	const int32 N = P.Num();
	for (int32 i = 0; i < N; ++i)
	{
		const int32 j = (i + 1) % N;
		const FVector2D Pi = P[i] - Nrm[i] * (Fe * 0.5f), Pj = P[j] - Nrm[j] * (Fe * 0.5f);
		const FVector2D Qi = P[i] + Nrm[i] * (Fe * 0.5f), Qj = P[j] + Nrm[j] * (Fe * 0.5f);
		Tris.Add(MakeTri(C, Pi, Pj, Fill, Fill, Fill));
		Tris.Add(MakeTri(Pi, Qi, Qj, Fill, C0, C0));
		Tris.Add(MakeTri(Pi, Qj, Pj, Fill, C0, Fill));
	}
	Flush(Canvas, Tris);
}

void ANZHorizonHUD::DrawRoundedRectStroke(float X, float Y, float W, float H, float Radius, float Stroke, const FLinearColor& Color)
{
	TArray<FVector2D> P, Nrm;
	// stroke centred on an outline inset by half the stroke, so the outer edge sits on the box
	RoundedRectOutline(X + Stroke * 0.5f, Y + Stroke * 0.5f, W - Stroke, H - Stroke, FMath::Max(0.f, Radius - Stroke * 0.5f), P, Nrm);
	const float Offs[4] = { -Stroke * 0.5f - Feather * 0.5f, -Stroke * 0.5f + Feather * 0.5f, Stroke * 0.5f - Feather * 0.5f, Stroke * 0.5f + Feather * 0.5f };
	const float Alph[4] = { 0.f, 1.f, 1.f, 0.f };
	TArray<FCanvasUVTri> Tris;
	const int32 N = P.Num();
	for (int32 i = 0; i < N; ++i)
	{
		const int32 j = (i + 1) % N;
		for (int32 k = 0; k < 3; ++k)
		{
			const FVector2D A0 = P[i] + Nrm[i] * Offs[k], A1 = P[i] + Nrm[i] * Offs[k + 1];
			const FVector2D B0 = P[j] + Nrm[j] * Offs[k], B1 = P[j] + Nrm[j] * Offs[k + 1];
			const FLinearColor Ca = WithA(Color, Alph[k]), Cb = WithA(Color, Alph[k + 1]);
			Tris.Add(MakeTri(A0, A1, B1, Ca, Cb, Cb));
			Tris.Add(MakeTri(A0, B1, B0, Ca, Cb, Ca));
		}
	}
	Flush(Canvas, Tris);
}

void ANZHorizonHUD::DrawLineAA(const FVector2D& A, const FVector2D& B, float Width, const FLinearColor& Color)
{
	const FVector2D D = (B - A).GetSafeNormal();
	if (D.IsNearlyZero()) return;
	const FVector2D Nn(-D.Y, D.X);
	const float H0 = FMath::Max(0.f, Width * 0.5f - Feather * 0.5f);
	const float H1 = Width * 0.5f + Feather * 0.5f;
	const float Core = (Width < Feather) ? Width / Feather : 1.f; // thin lines fade instead of thinning
	const FLinearColor Cc = WithA(Color, Core), C0 = WithA(Color, 0.f);
	TArray<FCanvasUVTri> Tris;
	auto Strip = [&](float O0, float O1, const FLinearColor& Ca, const FLinearColor& Cb)
	{
		Tris.Add(MakeTri(A + Nn * O0, A + Nn * O1, B + Nn * O1, Ca, Cb, Cb));
		Tris.Add(MakeTri(A + Nn * O0, B + Nn * O1, B + Nn * O0, Ca, Cb, Ca));
	};
	Strip(-H1, -H0, C0, Cc);
	Strip(-H0, H0, Cc, Cc);
	Strip(H0, H1, Cc, C0);
	Flush(Canvas, Tris);
}

void ANZHorizonHUD::DrawGlassCircle(float CX, float CY, float R, float FillAlpha)
{
	// soft shadow (legibility over snow and sky), then the glass fill
	DrawRadialGradient(CX, CY, R - 2.f * S, R + 20.f * S, Hex(Ink, 0.34f), Hex(Ink, 0.f));
	if (FillAlpha > 0.f)
	{
		DrawBand(CX, CY, 0.f, R, 0.f, 360.f, Hex(Glass, FillAlpha));
	}
}

void ANZHorizonHUD::DrawRim(float CX, float CY, float R)
{
	const float W = RimWidth * S;
	DrawBand(CX, CY, R - W, R, 0.f, 360.f, Hex(White, 0.34f));
}

// =====================================================================================================
// Minimap
// =====================================================================================================
void ANZHorizonHUD::DrawMiniMap(ANZChaosVehiclePawn* Car, float CX, float CY, float R, float SpeedKph)
{
	const float Dt = GetWorld() ? GetWorld()->GetDeltaSeconds() : 0.016f;
	// zoom out gently with speed (cm of world per pixel at 1080p)
	const float TargetZoom = 340.f + FMath::Clamp(SpeedKph, 0.f, 160.f) / 160.f * 120.f;
	MapZoom = (MapZoom <= 0.f) ? TargetZoom : FMath::FInterpTo(MapZoom, TargetZoom, Dt, 1.5f);
	const float CmPerPx = MapZoom / S;

	const FVector CarLoc = Car->GetActorLocation();
	const FVector2D CarXY(CarLoc.X, CarLoc.Y);
	const FVector Fwd3 = Car->GetActorForwardVector();
	FVector2D Fwd(Fwd3.X, Fwd3.Y);
	Fwd = Fwd.GetSafeNormal();
	if (Fwd.IsNearlyZero()) Fwd = FVector2D(1.f, 0.f);
	const FVector2D Right(-Fwd.Y, Fwd.X);
	const float MarkerOff = 0.30f * R; // look-ahead: player sits below centre
	const FVector2D Marker(CX, CY + MarkerOff);

	auto ScreenToUV = [&](const FVector2D& P) -> FVector2D
	{
		const FVector2D D = P - Marker;
		const FVector2D W = CarXY + Right * (D.X * CmPerPx) - Fwd * (D.Y * CmPerPx);
		return FVector2D((W.X + MapHalfX) / (2.f * MapHalfX), (W.Y + MapHalfY) / (2.f * MapHalfY));
	};

	DrawGlassCircle(CX, CY, R, 0.f);
	if (MapTex && MapTex->GetResource())
	{
		const int32 Segs = 128;
		const float RR = R - 0.5f * S;
		TArray<FCanvasUVTri> Tris;
		Tris.Reserve(Segs);
		const FLinearColor Tint(1.f, 1.f, 1.f, 0.93f);
		const FVector2D C(CX, CY);
		const FVector2D CUV = ScreenToUV(C);
		for (int32 i = 0; i < Segs; ++i)
		{
			const FVector2D P0 = Polar(CX, CY, RR, 360.f * i / Segs);
			const FVector2D P1 = Polar(CX, CY, RR, 360.f * (i + 1) / Segs);
			FCanvasUVTri T;
			T.V0_Pos = C; T.V1_Pos = P0; T.V2_Pos = P1;
			T.V0_UV = CUV; T.V1_UV = ScreenToUV(P0); T.V2_UV = ScreenToUV(P1);
			T.V0_Color = T.V1_Color = T.V2_Color = Tint;
			Tris.Add(T);
		}
		FCanvasTriangleItem Item(Tris, MapTex->GetResource());
		Item.BlendMode = SE_BLEND_Translucent;
		Canvas->DrawItem(Item);
	}
	else
	{
		DrawBand(CX, CY, 0.f, R, 0.f, 360.f, Hex(0x26332E, 0.93f));
	}
	// inner vignette for depth, then the rim (which also covers the textured fan's edge)
	DrawRadialGradient(CX, CY, R * 0.76f, R, Hex(Ink, 0.f), Hex(Ink, 0.42f));
	DrawRim(CX, CY, R);

	// player marker: white chevron with a dark keyline and a soft jade halo
	{
		DrawBand(Marker.X, Marker.Y, 0.f, 15.f * S, 0.f, 360.f, Hex(Jade, 0.22f));
		auto Chevron = [&](float K) -> TArray<FVector2D>
		{
			const float k = K * S;
			return { FVector2D(Marker.X, Marker.Y - 11.f * k), FVector2D(Marker.X + 8.5f * k, Marker.Y + 9.f * k),
			         FVector2D(Marker.X, Marker.Y + 4.5f * k), FVector2D(Marker.X - 8.5f * k, Marker.Y + 9.f * k) };
		};
		DrawPolygonAA(Chevron(1.22f), Hex(Ink, 0.85f), false);
		DrawPolygonAA(Chevron(1.0f), Hex(White, 1.f), false);
	}

	// north marker riding the rim (fades where the name plate overlaps the top of the rim)
	{
		const FVector2D North(0.f, -1.f); // world north is -Y
		const float Ang = FMath::RadiansToDegrees(FMath::Atan2(FVector2D::DotProduct(North, Right), FVector2D::DotProduct(North, Fwd)));
		const float A = FMath::Clamp((FMath::Abs(Ang) - 24.f) / 8.f, 0.f, 1.f);
		if (A > 0.01f)
		{
			const FVector2D P = Polar(CX, CY, R, Ang);
			const float NR = 12.5f * S;
			DrawBand(P.X, P.Y, 0.f, NR, 0.f, 360.f, Hex(Glass, 0.92f * A));
			DrawBand(P.X, P.Y, NR - RimWidth * S, NR, 0.f, 360.f, Hex(White, 0.34f * A));
			DrawTextAt(TEXT("N"), P.X, P.Y + 5.2f * S, EFace::SemiBold, 14.5f * S, Hex(White, A), EAlign::Center, 0.f, false);
		}
	}
}

void ANZHorizonHUD::DrawSpeedSign(float X, float Y, float R, int32 Limit)
{
	// New Zealand regulatory sign: white disc, red annulus, black figures
	DrawRadialGradient(X, Y, R - 1.f * S, R + 4.f * S, Hex(Ink, 0.40f), Hex(Ink, 0.f));
	DrawBand(X, Y, 0.f, R, 0.f, 360.f, Hex(0xFFFFFF));
	DrawBand(X, Y, R * 0.79f, R, 0.f, 360.f, Hex(SignRed), true, false);
	const FString Txt = FString::FromInt(Limit);
	const float Size = R * (Txt.Len() < 3 ? 0.95f : 0.78f);
	DrawTextAt(Txt, X, Y + Size * 0.355f, EFace::CondSemiBold, Size, Hex(0x111111), EAlign::Center, 0.f, false);
}

void ANZHorizonHUD::DrawRoadLabel(float MapCX, float MapTopY, float MinLeft)
{
	// Navigation plate: a glass pill sitting on the top of the minimap (same fill, rim and radius
	// language as the circles) holding the NZ speed-limit sign, the road name and the locality.
	const FNZHudRoad* Road = Roads.IsValidIndex(CurrentRoad) ? &Roads[CurrentRoad] : nullptr;
	const FString Name = (Road ? Road->Name : CurrentLocality).ToUpper();
	const FString Ref = Road ? Road->Ref.Replace(TEXT(" "), TEXT("")) : FString();
	const FString Sub = Road ? CurrentLocality.ToUpper() : FString();
	const bool bSign = Road && Road->SpeedLimitKph > 0;

	const float H = (Road ? 58.f : 42.f) * S;
	const float PadL = (bSign ? 9.f : 20.f) * S, PadR = 22.f * S;
	const float SignR = 20.f * S;
	const float TextX0 = PadL + (bSign ? SignR * 2.f + 12.f * S : 0.f);
	const float NameTrack = 0.6f * S, SubTrack = FMath::RoundToFloat(1.4f * S);
	const float MaxNameW = 340.f * S;
	float NameSize = 23.f * S;
	while (NameSize > 16.f * S && MeasureText(Name, MakeFont(EFace::CondSemiBold, NameSize), NameTrack) > MaxNameW)
	{
		NameSize -= 0.5f * S;
	}
	const float NameW = MeasureText(Name, MakeFont(EFace::CondSemiBold, NameSize), NameTrack);
	const float RefSize = 13.f * S, SubSize = 15.f * S;
	const float RefW = Ref.IsEmpty() ? 0.f : MeasureText(Ref, MakeFont(EFace::CondSemiBold, RefSize), FMath::RoundToFloat(0.3f * S)) + 12.f * S;
	const float SubW = (Ref.IsEmpty() ? 0.f : RefW + 8.f * S) + MeasureText(Sub, MakeFont(EFace::CondMedium, SubSize), SubTrack);
	const float W = FMath::RoundToFloat(TextX0 + FMath::Max(NameW, SubW) + PadR);
	float X = FMath::RoundToFloat(MapCX - W * 0.5f);
	X = FMath::Max(X, FMath::RoundToFloat(MinLeft));
	const float Y = FMath::RoundToFloat(MapTopY + 8.f * S - H); // overlaps the rim by 8 px: one object, not a floating caption

	DrawRoundedRect(X - 3.f * S, Y + 2.f * S, W + 6.f * S, H + 4.f * S, H * 0.5f, Hex(Ink, 0.30f), 14.f * S); // soft shadow
	DrawRoundedRect(X, Y, W, H, H * 0.5f, Hex(Glass, 0.80f));
	DrawRoundedRectStroke(X, Y, W, H, H * 0.5f, RimWidth * S, Hex(White, 0.34f));

	if (bSign)
	{
		DrawSpeedSign(X + PadL + SignR, Y + H * 0.5f, SignR, Road->SpeedLimitKph);
	}
	const float TX = X + TextX0;
	if (Road)
	{
		DrawTextAt(Name, TX, Y + 27.f * S, EFace::CondSemiBold, NameSize, Hex(White), EAlign::Left, NameTrack, false);
		float SX = TX;
		const float SY = Y + 47.f * S;
		if (!Ref.IsEmpty())
		{
			// state-highway tab
			DrawRoundedRect(FMath::RoundToFloat(SX), FMath::RoundToFloat(SY - 13.f * S), FMath::RoundToFloat(RefW), FMath::RoundToFloat(17.f * S), 3.5f * S, Hex(ShieldRed, 0.95f));
			DrawTextAt(Ref, SX + 6.f * S, SY, EFace::CondSemiBold, RefSize, Hex(0xFFFFFF), EAlign::Left, 0.3f * S, false);
			SX += RefW + 8.f * S;
		}
		DrawTextAt(Sub, SX, SY, EFace::CondMedium, SubSize, Hex(White, 0.72f), EAlign::Left, SubTrack, false);
	}
	else
	{
		DrawTextAt(Name, TX, Y + H * 0.5f + 8.f * S, EFace::CondSemiBold, NameSize, Hex(White), EAlign::Left, NameTrack, false);
	}
}

// =====================================================================================================
// Instrument: revs, gear, speed, units, aids
// =====================================================================================================
void ANZHorizonHUD::DrawInstrument(float CX, float CY, float R, float SpeedKph, int32 Gear, float RPM, float RedlineRPM)
{
	DrawGlassCircle(CX, CY, R, 0.70f);
	DrawRim(CX, CY, R);

	const float W = 8.f * S;                  // rev track thickness
	const float Ra = R - 19.f * S;            // rev track centre radius
	const float TickIn = Ra + W * 0.5f + 3.f * S, TickOut = R - 4.f * S; // graduated scale between track and rim
	const float A0 = -135.f, A1 = 135.f;
	const float MaxRpm = FMath::Max(RedlineRPM, 2000.f);
	const float RedFrac = FMath::Clamp((MaxRpm - 1100.f) / MaxRpm, 0.78f, 0.9f);
	const float Frac = FMath::Clamp(RPM / MaxRpm, 0.f, 1.f);
	const bool bRed = Frac >= RedFrac;
	auto AngOf = [&](float F) { return A0 + (A1 - A0) * F; };

	// track: neutral, then the redline zone tinted
	DrawBand(CX, CY, Ra - W * 0.5f, Ra + W * 0.5f, A0, AngOf(RedFrac), Hex(White, 0.20f));
	DrawBand(CX, CY, Ra - W * 0.5f, Ra + W * 0.5f, AngOf(RedFrac), A1, Hex(Red, 0.60f));
	// fill with a bright leading edge; the whole fill turns red at the redline
	if (Frac > 0.003f)
	{
		const FLinearColor FillC = bRed ? Hex(Red) : Hex(White);
		DrawBand(CX, CY, Ra - W * 0.5f, Ra + W * 0.5f, A0, AngOf(Frac), FillC);
		DrawLineAA(Polar(CX, CY, Ra - W * 0.85f, AngOf(Frac)), Polar(CX, CY, Ra + W * 0.85f, AngOf(Frac)), 3.f * S, FillC);
	}
	// graduated scale: major tick + numeral every 1000 rpm, minor tick every 500
	const int32 KMax = FMath::FloorToInt(MaxRpm / 500.f);
	for (int32 h = 0; h <= KMax; ++h)
	{
		const float F = h * 500.f / MaxRpm;
		const bool bMajor = (h % 2) == 0;
		const bool bTickRed = F >= RedFrac - 1e-4f;
		const bool bLit = F <= Frac + 1e-4f;
		const float A = AngOf(F);
		const FLinearColor TC = bTickRed ? Hex(Red, bMajor ? 0.95f : 0.7f) : Hex(White, bMajor ? (bLit ? 0.95f : 0.70f) : 0.38f);
		DrawLineAA(Polar(CX, CY, TickIn + (bMajor ? 0.f : 3.f * S), A), Polar(CX, CY, TickOut, A), (bMajor ? 2.0f : 1.5f) * S, TC);
		if (bMajor)
		{
			const FVector2D NP = Polar(CX, CY, Ra - W * 0.5f - 15.f * S, A);
			DrawTextAt(FString::FromInt(h / 2), NP.X, NP.Y + 5.4f * S, EFace::SemiBold, 15.f * S,
				bTickRed ? Hex(Red) : Hex(White, bLit ? 1.f : 0.78f), EAlign::Center, 0.f, false);
		}
	}

	// gear chip
	{
		const FString G = (Gear < 0) ? TEXT("R") : (Gear == 0 ? TEXT("N") : FString::FromInt(Gear));
		const float GW = 34.f * S, GY = CY - 43.f * S;
		const float X = FMath::RoundToFloat(CX - GW * 0.5f), Y = FMath::RoundToFloat(GY - GW * 0.5f);
		if (bRed)
		{
			DrawRoundedRect(X, Y, GW, GW, 8.f * S, Hex(Red, 0.95f));
		}
		else
		{
			DrawRoundedRect(X, Y, GW, GW, 8.f * S, Hex(White, 0.12f));
			DrawRoundedRectStroke(X, Y, GW, GW, 8.f * S, RimWidth * S, Hex(White, 0.45f));
		}
		DrawTextAt(G, CX, GY + 8.6f * S, EFace::SemiBold, 24.f * S, Hex(White), EAlign::Center, 0.f, false);
	}
	// speed + units
	DrawTextAt(FString::FromInt(FMath::RoundToInt(FMath::Abs(SpeedKph))), CX, CY + 38.f * S, EFace::SemiBold, 76.f * S, Hex(White), EAlign::Center);
	DrawTextAt(TEXT("km/h"), CX, CY + 61.f * S, EFace::Medium, 16.f * S, Hex(White, 0.72f), EAlign::Center, FMath::RoundToFloat(0.8f * S));
	// driver aids in the arc opening
	const float AY = CY + Ra * 0.80f + 10.f * S;
	DrawTextAt(TEXT("TCS"), CX - 23.f * S, AY, EFace::SemiBold, 13.f * S, Hex(White, 0.62f), EAlign::Center, FMath::RoundToFloat(1.f * S), false);
	DrawTextAt(TEXT("ABS"), CX + 23.f * S, AY, EFace::SemiBold, 13.f * S, Hex(White, 0.62f), EAlign::Center, FMath::RoundToFloat(1.f * S), false);
}

// =====================================================================================================
// Garage / fast travel / skill chain, in the same language
// =====================================================================================================
void ANZHorizonHUD::DrawPanels(ANZChaosVehiclePawn* Car, ANZHorizonGameMode* GM)
{
	const float W = Canvas->ClipX;
	const float SafeW = FMath::Min(W, Canvas->ClipY * 16.f / 9.f);
	const float Left = (W - SafeW) * 0.5f;

	if (GM->ChainPoints > 40.0f && Car->GetSpeedKph() > 25.0f && !GM->bGarageOpen && !GM->bFastTravelOpen)
	{
		const FString Label = GM->ChainLabel.ToUpper();
		const FString Pts = FString::Printf(TEXT("%.0f"), GM->ChainPoints);
		const FString Mul = FString::Printf(TEXT("x%.1f"), GM->ChainMultiplier);
		const float LW = MeasureText(Label, MakeFont(EFace::CondSemiBold, 15.f * S), FMath::RoundToFloat(1.2f * S));
		const float PW = MeasureText(Pts, MakeFont(EFace::SemiBold, 26.f * S), 0.f);
		const float MW = MeasureText(Mul, MakeFont(EFace::SemiBold, 15.f * S), 0.f);
		const float Gap = 14.f * S, Pad = 20.f * S;
		const float TW = LW + Gap + PW + Gap + MW + Pad * 2.f;
		const float X = FMath::RoundToFloat(W * 0.5f - TW * 0.5f), Y = FMath::RoundToFloat(40.f * S), H = FMath::RoundToFloat(44.f * S);
		DrawRoundedRect(X, Y, TW, H, H * 0.5f, Hex(Glass, 0.62f));
		DrawRoundedRectStroke(X, Y, TW, H, H * 0.5f, RimWidth * S, Hex(White, 0.30f));
		const float BL = Y + H * 0.5f + 9.f * S;
		float CXp = X + Pad;
		CXp += DrawTextAt(Label, CXp, Y + H * 0.5f + 5.5f * S, EFace::CondSemiBold, 15.f * S, Hex(White, 0.75f), EAlign::Left, 1.2f * S) + Gap;
		CXp += DrawTextAt(Pts, CXp, BL, EFace::SemiBold, 26.f * S, Hex(White)) + Gap;
		DrawTextAt(Mul, CXp, Y + H * 0.5f + 5.5f * S, EFace::SemiBold, 15.f * S, Hex(Jade));
	}

	auto Panel = [&](const FString& Title, const FString& Hint, const TArray<FString>& Rows, int32 Selected)
	{
		const float RowH = 30.f * S, Pad = 22.f * S;
		float MaxW = MeasureText(Title, MakeFont(EFace::CondSemiBold, 20.f * S), FMath::RoundToFloat(1.0f * S)) + 24.f * S
			+ MeasureText(Hint, MakeFont(EFace::CondMedium, 13.f * S), FMath::RoundToFloat(1.0f * S));
		for (const FString& Row : Rows) MaxW = FMath::Max(MaxW, MeasureText(Row, MakeFont(EFace::Medium, 16.f * S), 0.f) + 18.f * S);
		const float PW = FMath::RoundToFloat(MaxW + Pad * 2.f);
		const float PH = FMath::RoundToFloat(Pad * 2.f + 34.f * S + Rows.Num() * RowH);
		const float X = FMath::RoundToFloat(Left + MarginX * S), Y = FMath::RoundToFloat(90.f * S);
		DrawRoundedRect(X, Y, PW, PH, 14.f * S, Hex(Glass, 0.84f));
		DrawRoundedRectStroke(X, Y, PW, PH, 14.f * S, RimWidth * S, Hex(White, 0.30f));
		const float TB = Y + Pad + 16.f * S;
		const float TWd = DrawTextAt(Title, X + Pad, TB, EFace::CondSemiBold, 20.f * S, Hex(White), EAlign::Left, 1.0f * S);
		DrawTextAt(Hint, X + Pad + TWd + 24.f * S, TB, EFace::CondMedium, 13.f * S, Hex(White, 0.55f), EAlign::Left, 1.0f * S);
		for (int32 i = 0; i < Rows.Num(); ++i)
		{
			const float RY = Y + Pad + 34.f * S + i * RowH;
			const bool bSel = (i == Selected);
			if (bSel)
			{
				DrawRoundedRect(X + Pad - 10.f * S, RY + 2.f * S, PW - Pad * 2.f + 20.f * S, RowH - 4.f * S, 6.f * S, Hex(White, 0.10f));
				DrawRoundedRect(X + Pad - 10.f * S, RY + 2.f * S, 3.f * S, RowH - 4.f * S, 1.5f * S, Hex(Jade));
			}
			DrawTextAt(Rows[i], X + Pad + 8.f * S, RY + RowH * 0.5f + 5.5f * S, EFace::Medium, 16.f * S, Hex(White, bSel ? 1.f : 0.78f));
		}
	};

	// -NZHudPanelTest draws the garage panel during captures (layout check with every car name)
	static const bool bPanelTest = FParse::Param(FCommandLine::Get(), TEXT("NZHudPanelTest"));
	if (GM->bGarageOpen || bPanelTest)
	{
		TArray<FString> Rows;
		for (const FNZCarSpec& Spec : FNZCarCatalog::GetAllCars())
		{
			Rows.Add(FString::Printf(TEXT("%s    PI %d  ·  %.0f hp"), *Spec.DisplayName(), Spec.PIRating, Spec.Horsepower));
		}
		Panel(TEXT("GARAGE"), TEXT("[ ]  SWAP     C  PAINT"), Rows, Car->ActiveCarIndex);
	}
	else if (GM->bFastTravelOpen)
	{
		TArray<FString> Rows;
		for (int32 i = 0; i < GM->SpawnSpots.Num(); ++i)
		{
			Rows.Add(FString::Printf(TEXT("%d    %s"), i + 1, *GM->SpawnSpots[i].Name));
		}
		Panel(TEXT("FAST TRAVEL"), TEXT("M  CLOSE"), Rows, INDEX_NONE);
	}
}

// =====================================================================================================
// Frame
// =====================================================================================================
void ANZHorizonHUD::DrawHUD()
{
	Super::DrawHUD();
	if (!Canvas || !GEngine) return;

	ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(GetOwningPawn());
	ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this));
	if (!Car || !GM || GM->bPhotoModeActive) return;

	const float W = Canvas->ClipX;
	const float H = Canvas->ClipY;
	// HUD lives in a centred 16:9 safe area (ultrawide keeps it near the action), scaled to fit it
	const float SafeW = FMath::Min(W, H * 16.f / 9.f);
	const float Left = (W - SafeW) * 0.5f;
	S = FMath::Max(0.5f, FMath::Min(H / 1080.f, SafeW / 1920.f));

	const FNZCarSpec& Spec = Car->GetActiveCarSpec();
	const float SpeedKph = Car->GetSpeedKph();
	const int32 Gear = Car->GetCurrentGear();
	const float Dt = GetWorld() ? GetWorld()->GetDeltaSeconds() : 0.016f;
	const float RawRpm = Car->GetEngineRPM();
	RpmShown = (RpmShown <= 0.f) ? RawRpm : FMath::FInterpTo(RpmShown, RawRpm, Dt, 20.f);

	const double Now = GetWorld() ? GetWorld()->GetRealTimeSeconds() : 0.0;
	if (Now >= NextLookupTime)
	{
		const FVector L = Car->GetActorLocation();
		UpdateLocation(FVector2D(L.X, L.Y));
		NextLookupTime = Now + 0.25;
		static const bool bHudLog = FParse::Param(FCommandLine::Get(), TEXT("NZHudLog"));
		if (bHudLog) UE_LOG(LogTemp, Display, TEXT("[NZHUD] kph=%.1f rpm=%.0f shown=%.0f gear=%d road=%s"), SpeedKph, RawRpm, RpmShown, Gear,
			Roads.IsValidIndex(CurrentRoad) ? *Roads[CurrentRoad].Name : TEXT("-"));
	}

	const float R = CircleR * S;
	const float CY = H - MarginBottom * S - R;

	// bottom-left: map with the navigation plate (limit, road, locality) on top
	const float MCX = Left + MarginX * S + R;
	DrawMiniMap(Car, MCX, CY, R, SpeedKph);
	DrawRoadLabel(MCX, CY - R, Left + 24.f * S);

	// bottom-right: instrument
	const float ICX = Left + SafeW - MarginX * S - R;
	DrawInstrument(ICX, CY, R, SpeedKph, Gear, RpmShown, Spec.RedlineRPM);

	DrawPanels(Car, GM);
}
