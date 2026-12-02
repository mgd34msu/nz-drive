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
		// Clean road hierarchy for radar (Highways + Secondary + Tertiary; avoids messy residential driveway clutter!)
		if (Kind != TEXT("Highway") && Kind != TEXT("Secondary") && Kind != TEXT("Tertiary")) continue;

		const TArray<TSharedPtr<FJsonValue>>* PtsJson = nullptr;
		if (!Obj->TryGetArrayField(TEXT("points_cm"), PtsJson) || !PtsJson || PtsJson->Num() < 2) continue;

		FNZMiniRoad Road;
		Road.bIsHighway = (Kind == TEXT("Highway") || Kind == TEXT("Secondary"));
		Road.Bounds = FBox2D(ForceInit);
		const int32 Step = FMath::Max(1, PtsJson->Num() > 40 ? 2 : 1);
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
	const float DialSize = 218.f * S;
	const float TachX = W - 134.f * S;
	const float TachY = H - 126.f * S;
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

	// Sleek glowing Gear Indicator Badge tucked cleanly into lower-right open quadrant of dial!
	const float GX = TachX + 54.f * S;
	const float GY = TachY + 52.f * S;
	const float GR = 21.f * S;
	DrawFilledDisc(Canvas, GX, GY, GR + 2.f * S, 32, FLinearColor(0.015f, 0.02f, 0.03f, 0.86f));
	const FLinearColor GearCol = (RpmFrac > 0.84f) ? FLinearColor(1.0f, 0.22f, 0.22f, 1.0f) : FLinearColor(0.96f, 0.98f, 1.0f, 1.0f);
	const FString GearStr = (Gear < 0) ? TEXT("R") : (Gear == 0 ? TEXT("N") : FString::FromInt(Gear));
	DrawMotorsportString(Canvas, GearStr, GX - 0.5f * S, GY - 10.f * S, 12.f * S, 20.f * S, 2.8f * S, 2.4f * S, GearCol);

	// =================================================================================================
	// 3. BOTTOM-LEFT: BESPOKE CIRCULAR FROSTED-GLASS NAVIGATION RADAR (FORZA HORIZON 5 STYLE!)
	// =================================================================================================
	const float RadarSize = 188.f * S;
	const float MapX = 122.f * S;
	const float MapY = H - 120.f * S;
	const float MapR = RadarSize * 0.445f;
	const float ViewRangeCm = 42000.0f;
	const float CmToPx = (MapR - 6.0f * S) / ViewRangeCm;

	if (RadarDiscTex)
	{
		DrawTexture(RadarDiscTex, MapX - RadarSize * 0.5f, MapY - RadarSize * 0.5f, RadarSize, RadarSize, 0.f, 0.f, 1.f, 1.f, FLinearColor::White, BLEND_Translucent);
	}
	else
	{
		DrawFilledDisc(Canvas, MapX, MapY, MapR, 48, FLinearColor(0.04f, 0.06f, 0.09f, 0.74f));
	}

	const FVector CarLoc = Car->GetActorLocation();
	const FVector2D CarXY(CarLoc.X, CarLoc.Y);
	const FVector Fwd3 = Car->GetActorForwardVector();
	const FVector2D Fwd2D = FVector2D(Fwd3.X, Fwd3.Y).GetSafeNormal();
	const FVector2D Right2D(-Fwd2D.Y, Fwd2D.X);
	const FBox2D ViewBox(CarXY - FVector2D(ViewRangeCm * 1.25f), CarXY + FVector2D(ViewRangeCm * 1.25f));
	const float ClipR = MapR - 5.5f * S;

	auto WorldToMap = [&](const FVector2D& Pt) -> FVector2D
	{
		const FVector2D Delta = Pt - CarXY;
		return FVector2D(MapX + FVector2D::DotProduct(Delta, Right2D) * CmToPx,
		                 MapY - FVector2D::DotProduct(Delta, Fwd2D) * CmToPx);
	};

	// Exact line-circle clipping so roads terminate smoothly inside the circular frosted radar!
	auto ClipToCircle = [&](FVector2D& A, FVector2D& B) -> bool
	{
		const FVector2D C(MapX, MapY);
		const FVector2D DA = A - C;
		const FVector2D D = B - A;
		const float a = FVector2D::DotProduct(D, D);
		if (a < 1e-4f) return DA.SizeSquared() <= ClipR * ClipR;
		const float b = 2.0f * FVector2D::DotProduct(DA, D);
		const float c = FVector2D::DotProduct(DA, DA) - ClipR * ClipR;
		const float Disc = b * b - 4.0f * a * c;
		if (Disc < 0.0f) return false;
		const float Sq = FMath::Sqrt(Disc);
		const float t0 = FMath::Clamp((-b - Sq) / (2.0f * a), 0.0f, 1.0f);
		const float t1 = FMath::Clamp((-b + Sq) / (2.0f * a), 0.0f, 1.0f);
		if (t1 <= t0 + 0.001f) return false;
		const FVector2D OrigA = A;
		A = OrigA + D * t0;
		B = OrigA + D * t1;
		return true;
	};

	// Pass 1: Dark road casing for crisp contrast
	for (const FNZMiniRoad& Road : MiniRoads)
	{
		if (!Road.Bounds.Intersect(ViewBox)) continue;
		const float WCase = (Road.bIsHighway ? 7.6f : 4.6f) * S;
		const FLinearColor CCol(0.015f, 0.022f, 0.032f, 0.84f);
		for (int32 i = 0; i + 1 < Road.PointsCm.Num(); ++i)
		{
			FVector2D A = WorldToMap(Road.PointsCm[i]);
			FVector2D B = WorldToMap(Road.PointsCm[i + 1]);
			if (ClipToCircle(A, B)) DrawThickSegment(Canvas, A, B, WCase, CCol);
		}
	}
	// Pass 2: Clean luminous highway & muted secondary ribbons
	for (const FNZMiniRoad& Road : MiniRoads)
	{
		if (!Road.Bounds.Intersect(ViewBox)) continue;
		const float WFill = (Road.bIsHighway ? 4.6f : 2.5f) * S;
		const FLinearColor FCol = Road.bIsHighway
			? FLinearColor(0.90f, 0.93f, 0.97f, 0.95f)
			: FLinearColor(0.56f, 0.64f, 0.72f, 0.74f);
		for (int32 i = 0; i + 1 < Road.PointsCm.Num(); ++i)
		{
			FVector2D A = WorldToMap(Road.PointsCm[i]);
			FVector2D B = WorldToMap(Road.PointsCm[i + 1]);
			if (ClipToCircle(A, B)) DrawThickSegment(Canvas, A, B, WFill, FCol);
		}
	}

	// Crisp shadowed directional player arrow at radar center
	DrawFilledTri(Canvas, FVector2D(MapX, MapY - 12.f * S), FVector2D(MapX - 8.5f * S, MapY + 9.5f * S), FVector2D(MapX, MapY + 4.5f * S), FLinearColor(0.01f, 0.015f, 0.025f, 0.90f));
	DrawFilledTri(Canvas, FVector2D(MapX, MapY - 12.f * S), FVector2D(MapX, MapY + 4.5f * S), FVector2D(MapX + 8.5f * S, MapY + 9.5f * S), FLinearColor(0.01f, 0.015f, 0.025f, 0.90f));
	DrawFilledTri(Canvas, FVector2D(MapX, MapY - 9.5f * S), FVector2D(MapX - 6.2f * S, MapY + 7.2f * S), FVector2D(MapX, MapY + 3.2f * S), FLinearColor(0.98f, 0.99f, 1.0f, 1.0f));
	DrawFilledTri(Canvas, FVector2D(MapX, MapY - 9.5f * S), FVector2D(MapX, MapY + 3.2f * S), FVector2D(MapX + 6.2f * S, MapY + 7.2f * S), FLinearColor(0.84f, 0.88f, 0.94f, 1.0f));

	// Sleek North compass pip rotating smoothly around radar perimeter
	const float YawRad = FMath::DegreesToRadians(-Car->GetActorRotation().Yaw - 90.0f);
	const float NX = MapX + FMath::Cos(YawRad) * (MapR - 2.0f * S);
	const float NY = MapY + FMath::Sin(YawRad) * (MapR - 2.0f * S);
	DrawFilledDisc(Canvas, NX, NY, 8.5f * S, 18, FLinearColor(0.06f, 0.08f, 0.12f, 0.92f));
	DrawMotorsportChar(Canvas, 'N', NX - 3.6f * S, NY - 4.6f * S, 7.2f * S, 9.2f * S, 1.6f * S, 0.f, FLinearColor(0.96f, 0.28f, 0.26f, 1.0f));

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
