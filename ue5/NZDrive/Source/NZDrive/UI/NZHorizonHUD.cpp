#include "UI/NZHorizonHUD.h"
#include "Vehicles/NZChaosVehiclePawn.h"
#include "Vehicles/NZVehicleData.h"
#include "Gameplay/NZHorizonGameMode.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "CanvasItem.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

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

static void DrawFilledRingArc(UCanvas* Canvas, float CX, float CY, float InnerR, float OuterR, float StartDeg, float EndDeg, int32 Segs, const FLinearColor& Color)
{
	if (!Canvas || !Canvas->Canvas || Segs < 1 || FMath::Abs(EndDeg - StartDeg) < 0.01f) return;
	TArray<FCanvasUVTri> Tris;
	Tris.Reserve(Segs * 2);
	for (int32 i = 0; i < Segs; ++i)
	{
		const float A0 = FMath::DegreesToRadians(FMath::Lerp(StartDeg, EndDeg, static_cast<float>(i) / Segs));
		const float A1 = FMath::DegreesToRadians(FMath::Lerp(StartDeg, EndDeg, static_cast<float>(i + 1) / Segs));
		const FVector2D I0(CX + FMath::Cos(A0) * InnerR, CY + FMath::Sin(A0) * InnerR);
		const FVector2D O0(CX + FMath::Cos(A0) * OuterR, CY + FMath::Sin(A0) * OuterR);
		const FVector2D I1(CX + FMath::Cos(A1) * InnerR, CY + FMath::Sin(A1) * InnerR);
		const FVector2D O1(CX + FMath::Cos(A1) * OuterR, CY + FMath::Sin(A1) * OuterR);

		FCanvasUVTri T1, T2;
		T1.V0_Pos = I0; T1.V1_Pos = O0; T1.V2_Pos = O1;
		T2.V0_Pos = I0; T2.V1_Pos = O1; T2.V2_Pos = I1;
		T1.V0_UV = T1.V1_UV = T1.V2_UV = FVector2D(0.5f, 0.5f);
		T2.V0_UV = T2.V1_UV = T2.V2_UV = FVector2D(0.5f, 0.5f);
		T1.V0_Color = T1.V1_Color = T1.V2_Color = Color;
		T2.V0_Color = T2.V1_Color = T2.V2_Color = Color;
		Tris.Add(T1);
		Tris.Add(T2);
	}
	FCanvasTriangleItem Item(Tris, GWhiteTexture);
	Item.BlendMode = SE_BLEND_Translucent;
	Canvas->DrawItem(Item);
}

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

static void DrawThickSegment(UCanvas* Canvas, const FVector2D& A, const FVector2D& B, float Width, const FLinearColor& Color)
{
	const FVector2D D = B - A;
	const float Len = D.Size();
	if (Len < 0.25f) return;
	const FVector2D N(-D.Y / Len * (Width * 0.5f), D.X / Len * (Width * 0.5f));
	DrawFilledQuad(Canvas, A - N, A + N, B + N, B - N, Color);
}

void ANZHorizonHUD::BeginPlay()
{
	Super::BeginPlay();
	LoadMiniMapRoads();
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
		if (Kind != TEXT("Highway") && Kind != TEXT("Secondary") && Kind != TEXT("Tertiary") && Kind != TEXT("Residential")) continue;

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
	UE_LOG(LogTemp, Log, TEXT("[NZHorizonHUD] Loaded %d 1:1 GPS road ribbons for navigation radar!"), MiniRoads.Num());
}

void ANZHorizonHUD::DrawHUD()
{
	Super::DrawHUD();
	if (!Canvas || !GEngine) return;

	ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(GetOwningPawn());
	ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this));
	if (!Car || !GM) return;

	// Hide HUD cleanly in pure Photo Mode or Showcase Close-Up cameras (modes 5-7)
	if (GM->bPhotoModeActive) return;

	UFont* Font = GEngine->GetLargeFont();
	UFont* SmallFont = GEngine->GetSmallFont();
	const float W = Canvas->ClipX;
	const float H = Canvas->ClipY;
	const float S = FMath::Clamp(H / 1080.0f, 0.65f, 1.5f);

	const FNZCarSpec& Spec = Car->GetActiveCarSpec();
	const float SpeedKph = Car->GetSpeedKph();
	const float RPM = Car->GetEngineRPM();
	const int32 Gear = Car->GetCurrentGear();

	// 1. Sleek Top-Center Skill Chain Pill (ONLY while actively driving & chaining skills!)
	if (GM->ChainPoints > 40.0f && SpeedKph > 20.0f)
	{
		const FString ChainTxt = FString::Printf(TEXT("%s   %.0f  x%.1f"), *GM->ChainLabel, GM->ChainPoints, GM->ChainMultiplier);
		float TW = 0.f, TH = 0.f;
		GetTextSize(ChainTxt, TW, TH, Font, 1.05f * S);
		const float CX = (W - TW) * 0.5f;
		DrawRect(FLinearColor(0.03f, 0.04f, 0.06f, 0.68f), CX - 20.f * S, 32.f * S, TW + 40.f * S, TH + 14.f * S);
		DrawRect(FLinearColor(0.96f, 0.72f, 0.14f, 0.95f), CX - 20.f * S, 32.f * S + TH + 12.f * S, TW + 40.f * S, 2.5f * S);
		DrawText(ChainTxt, FLinearColor(0.98f, 0.96f, 0.90f, 1.0f), CX, 38.f * S, Font, 1.05f * S);
	}
	else if (GM->BannerTimer > 0.0f && GM->BannerTimer < 4.5f)
	{
		const float Alpha = FMath::Clamp(GM->BannerTimer, 0.0f, 1.0f);
		float TW = 0.f, TH = 0.f;
		GetTextSize(GM->BannerTitle, TW, TH, Font, 1.0f * S);
		const float CX = (W - TW) * 0.5f;
		DrawText(GM->BannerTitle, FLinearColor(0.f, 0.f, 0.f, 0.55f * Alpha), CX + 1.5f, 38.f * S + 1.5f, Font, 1.0f * S);
		DrawText(GM->BannerTitle, FLinearColor(1.f, 1.f, 1.f, 0.95f * Alpha), CX, 38.f * S, Font, 1.0f * S);
	}

	// =================================================================================================
	// 2. BOTTOM-RIGHT: MODERN SMOKED-GLASS AUTOMOTIVE TACHOMETER & DIGITAL TELEMETRY CLUSTER (FH5/GT7)
	// =================================================================================================
	const float TachR = 88.f * S;
	const float TachX = W - 134.f * S;
	const float TachY = H - 122.f * S;
	const float StartDeg = 135.f;
	const float SweepDeg = 250.f;

	// Soft multi-layer dark smoked-glass backing disc + subtle satin bezel
	DrawFilledDisc(Canvas, TachX, TachY, TachR + 10.f * S, 48, FLinearColor(0.01f, 0.015f, 0.022f, 0.28f));
	DrawFilledDisc(Canvas, TachX, TachY, TachR + 4.f * S, 48, FLinearColor(0.025f, 0.030f, 0.040f, 0.72f));
	DrawFilledRingArc(Canvas, TachX, TachY, TachR + 2.5f * S, TachR + 4.2f * S, 0.f, 360.f, 48, FLinearColor(0.85f, 0.88f, 0.92f, 0.26f));
	// Inner dial recession ring
	DrawFilledDisc(Canvas, TachX, TachY, TachR - 14.f * S, 44, FLinearColor(0.012f, 0.015f, 0.022f, 0.42f));

	// Segmented track background arc + crimson redline band (82%-100% RPM)
	const float TrackIn = TachR - 11.f * S;
	const float TrackOut = TachR - 3.5f * S;
	DrawFilledRingArc(Canvas, TachX, TachY, TrackIn, TrackOut, StartDeg, StartDeg + SweepDeg * 0.82f, 32, FLinearColor(0.28f, 0.31f, 0.36f, 0.42f));
	DrawFilledRingArc(Canvas, TachX, TachY, TrackIn, TrackOut, StartDeg + SweepDeg * 0.82f, StartDeg + SweepDeg, 12, FLinearColor(0.88f, 0.12f, 0.14f, 0.78f));

	// Live RPM illuminated sweep + tapered glowing needle
	const float MaxRpm = FMath::Max(Spec.RedlineRPM, 1000.f);
	const float RpmFrac = FMath::Clamp(RPM / MaxRpm, 0.0f, 1.0f);
	const FLinearColor ActiveRpmCol = (RpmFrac > 0.84f)
		? FLinearColor(1.0f, 0.18f, 0.18f, 0.98f)
		: ((RpmFrac > 0.68f) ? FLinearColor(1.0f, 0.78f, 0.22f, 0.96f) : FLinearColor(0.96f, 0.98f, 1.0f, 0.94f));
	if (RpmFrac > 0.01f)
	{
		DrawFilledRingArc(Canvas, TachX, TachY, TrackIn, TrackOut, StartDeg, StartDeg + SweepDeg * RpmFrac, 30, ActiveRpmCol);
	}

	// Crisp radial RPM graduation ticks (major every 1k RPM, minor every 500 RPM)
	const int32 MaxK = FMath::Clamp(FMath::RoundToInt(MaxRpm / 1000.f), 6, 10);
	for (int32 t = 0; t <= MaxK * 2; ++t)
	{
		const bool bMajor = (t % 2 == 0);
		const float Frac = static_cast<float>(t) / static_cast<float>(MaxK * 2);
		const float Ang = FMath::DegreesToRadians(StartDeg + SweepDeg * Frac);
		const float C = FMath::Cos(Ang), Sn = FMath::Sin(Ang);
		const float R0 = bMajor ? (TrackIn - 7.f * S) : (TrackIn - 3.5f * S);
		const float R1 = TrackOut + 0.5f * S;
		const FLinearColor TickCol = (Frac >= 0.82f)
			? FLinearColor(0.98f, 0.22f, 0.22f, bMajor ? 0.95f : 0.65f)
			: FLinearColor(0.92f, 0.95f, 0.98f, bMajor ? 0.85f : 0.42f);
		DrawThickSegment(Canvas, FVector2D(TachX + C * R0, TachY + Sn * R0), FVector2D(TachX + C * R1, TachY + Sn * R1), bMajor ? (2.2f * S) : (1.2f * S), TickCol);

		// Crisp RPM numerals (0, 2, 4, 6, 8...) tucked neatly inside major even ticks
		if (bMajor && ((t / 2) % 2 == 0 || (t / 2) == MaxK))
		{
			const FString NumStr = FString::FromInt(t / 2);
			float NW = 0.f, NH = 0.f;
			GetTextSize(NumStr, NW, NH, SmallFont, 0.82f * S);
			const float RN = TrackIn - 16.f * S;
			DrawText(NumStr, (Frac >= 0.82f) ? FLinearColor(1.f, 0.30f, 0.28f, 0.92f) : FLinearColor(0.78f, 0.82f, 0.88f, 0.82f),
				TachX + C * RN - NW * 0.5f, TachY + Sn * RN - NH * 0.5f, SmallFont, 0.82f * S);
		}
	}

	// Sleek tapered RPM pointer needle right on the outer track
	{
		const float NAng = FMath::DegreesToRadians(StartDeg + SweepDeg * RpmFrac);
		const FVector2D NDir(FMath::Cos(NAng), FMath::Sin(NAng));
		const FVector2D NPerp(-NDir.Y, NDir.X);
		const FVector2D Tip = FVector2D(TachX, TachY) + NDir * (TrackOut + 2.f * S);
		const FVector2D BaseL = FVector2D(TachX, TachY) + NDir * (TrackIn - 9.f * S) - NPerp * (2.6f * S);
		const FVector2D BaseR = FVector2D(TachX, TachY) + NDir * (TrackIn - 9.f * S) + NPerp * (2.6f * S);
		DrawFilledTri(Canvas, Tip, BaseL, BaseR, FLinearColor(1.0f, 0.22f, 0.20f, 0.98f));
	}

	// Bold centered digital speedometer readout
	const FString SpdStr = FString::Printf(TEXT("%d"), FMath::RoundToInt(SpeedKph));
	float SpdW = 0.f, SpdH = 0.f;
	GetTextSize(SpdStr, SpdW, SpdH, Font, 2.35f * S);
	DrawText(SpdStr, FLinearColor(0.f, 0.f, 0.f, 0.65f), TachX - SpdW * 0.5f + 2.f, TachY - 28.f * S + 2.f, Font, 2.35f * S);
	DrawText(SpdStr, FLinearColor(0.98f, 0.99f, 1.0f, 1.0f), TachX - SpdW * 0.5f, TachY - 28.f * S, Font, 2.35f * S);

	float UnitW = 0.f, UnitH = 0.f;
	GetTextSize(TEXT("KM/H"), UnitW, UnitH, SmallFont, 0.85f * S);
	DrawText(TEXT("KM/H"), FLinearColor(0.68f, 0.74f, 0.82f, 0.86f), TachX - UnitW * 0.5f, TachY + 21.f * S, SmallFont, 0.85f * S);

	// Crisp dark-glass Gear Badge nestled cleanly at lower-right of the dial
	const float GX = TachX + 52.f * S;
	const float GY = TachY + 48.f * S;
	const float GR = 20.f * S;
	DrawFilledDisc(Canvas, GX, GY, GR + 2.f * S, 32, FLinearColor(0.015f, 0.02f, 0.03f, 0.88f));
	const FLinearColor GearRingCol = (RpmFrac > 0.84f) ? FLinearColor(0.96f, 0.16f, 0.18f, 0.95f) : FLinearColor(0.88f, 0.92f, 0.96f, 0.72f);
	DrawFilledRingArc(Canvas, GX, GY, GR - 2.2f * S, GR, 0.f, 360.f, 32, GearRingCol);
	const FString GearStr = (Gear < 0) ? TEXT("R") : (Gear == 0 ? TEXT("N") : FString::FromInt(Gear));
	float GW = 0.f, GH = 0.f;
	GetTextSize(GearStr, GW, GH, Font, 1.15f * S);
	DrawText(GearStr, FLinearColor::White, GX - GW * 0.5f, GY - GH * 0.5f, Font, 1.15f * S);

	// Subtle compact assist indicator pills (ABS / TCS) cleanly tucked below dial — ZERO raw debug car-model strings!
	const float PillY = TachY + 56.f * S;
	const auto DrawAssistPill = [&](float PX, const TCHAR* Label, bool bActive)
	{
		const float PW = 30.f * S, PH = 15.f * S;
		DrawRect(FLinearColor(0.02f, 0.025f, 0.035f, bActive ? 0.72f : 0.35f), PX, PillY, PW, PH);
		float LW = 0.f, LH = 0.f;
		GetTextSize(Label, LW, LH, SmallFont, 0.72f * S);
		DrawText(Label, bActive ? FLinearColor(0.92f, 0.95f, 1.0f, 0.88f) : FLinearColor(0.45f, 0.48f, 0.52f, 0.45f),
			PX + (PW - LW) * 0.5f, PillY + (PH - LH) * 0.5f, SmallFont, 0.72f * S);
	};
	DrawAssistPill(TachX - 34.f * S, TEXT("ABS"), Car->bABSEnabled);
	DrawAssistPill(TachX + 0.f * S, TEXT("TCS"), Car->bTCSEnabled);

	// =================================================================================================
	// 3. BOTTOM-LEFT: SLEEK AUTOMOTIVE NAVIGATION RADAR (DARK TRANSLUCENT FRAME + CRISP ROAD HIERARCHY)
	// =================================================================================================
	const float MapW = 196.f * S;
	const float MapH = 148.f * S;
	const float MapL = 36.f * S;
	const float MapT = H - MapH - 36.f * S;
	const float MapCX = MapL + MapW * 0.5f;
	const float MapCY = MapT + MapH * 0.54f;
	const float ViewRangeCm = 46000.0f;
	const float CmToPx = (MapH * 0.48f) / ViewRangeCm;

	// Outer subtle shadow & smoked slate-charcoal map backdrop
	DrawRect(FLinearColor(0.01f, 0.014f, 0.020f, 0.34f), MapL - 4.f * S, MapT - 4.f * S, MapW + 8.f * S, MapH + 8.f * S);
	DrawRect(FLinearColor(0.035f, 0.048f, 0.064f, 0.74f), MapL, MapT, MapW, MapH);

	// Subtle dark topographic grid lines inside map frame
	for (int32 gx = 1; gx <= 3; ++gx)
	{
		const float X = MapL + MapW * (gx / 4.0f);
		DrawThickSegment(Canvas, FVector2D(X, MapT + 2.f), FVector2D(X, MapT + MapH - 2.f), 1.0f, FLinearColor(0.28f, 0.36f, 0.46f, 0.14f));
	}
	for (int32 gy = 1; gy <= 2; ++gy)
	{
		const float Y = MapT + MapH * (gy / 3.0f);
		DrawThickSegment(Canvas, FVector2D(MapL + 2.f, Y), FVector2D(MapL + MapW - 2.f, Y), 1.0f, FLinearColor(0.28f, 0.36f, 0.46f, 0.14f));
	}

	const FVector CarLoc = Car->GetActorLocation();
	const FVector2D CarXY(CarLoc.X, CarLoc.Y);
	const FVector Fwd3 = Car->GetActorForwardVector();
	const FVector2D Fwd2D = FVector2D(Fwd3.X, Fwd3.Y).GetSafeNormal();
	const FVector2D Right2D(-Fwd2D.Y, Fwd2D.X);
	const FBox2D ViewBox(CarXY - FVector2D(ViewRangeCm * 1.45f), CarXY + FVector2D(ViewRangeCm * 1.45f));

	auto WorldToMap = [&](const FVector2D& Pt) -> FVector2D
	{
		const FVector2D Delta = Pt - CarXY;
		return FVector2D(MapCX + FVector2D::DotProduct(Delta, Right2D) * CmToPx,
		                 MapCY - FVector2D::DotProduct(Delta, Fwd2D) * CmToPx);
	};

	const float Pad = 4.f * S;
	const float MinX = MapL + Pad, MaxX = MapL + MapW - Pad;
	const float MinY = MapT + Pad, MaxY = MapT + MapH - Pad;

	// Cohen-Sutherland-style segment clip to map rectangle
	auto ClipSeg = [&](FVector2D& A, FVector2D& B) -> bool
	{
		float t0 = 0.0f, t1 = 1.0f;
		const float dx = B.X - A.X, dy = B.Y - A.Y;
		auto ClipTest = [&](float p, float q) -> bool
		{
			if (FMath::Abs(p) < 1e-6f) return q >= 0.0f;
			const float r = q / p;
			if (p < 0.0f) { if (r > t1) return false; if (r > t0) t0 = r; }
			else { if (r < t0) return false; if (r < t1) t1 = r; }
			return true;
		};
		if (!ClipTest(-dx, A.X - MinX)) return false;
		if (!ClipTest( dx, MaxX - A.X)) return false;
		if (!ClipTest(-dy, A.Y - MinY)) return false;
		if (!ClipTest( dy, MaxY - A.Y)) return false;
		const FVector2D OrigA = A;
		A = OrigA + FVector2D(dx * t0, dy * t0);
		B = OrigA + FVector2D(dx * t1, dy * t1);
		return true;
	};

	// Pass 1: Dark road casing for clean cartographic depth
	for (const FNZMiniRoad& Road : MiniRoads)
	{
		if (!Road.Bounds.Intersect(ViewBox)) continue;
		const float WCase = (Road.bIsHighway ? 6.5f : 4.2f) * S;
		const FLinearColor CCol(0.015f, 0.022f, 0.032f, 0.85f);
		for (int32 i = 0; i + 1 < Road.PointsCm.Num(); ++i)
		{
			FVector2D A = WorldToMap(Road.PointsCm[i]);
			FVector2D B = WorldToMap(Road.PointsCm[i + 1]);
			if (ClipSeg(A, B)) DrawThickSegment(Canvas, A, B, WCase, CCol);
		}
	}
	// Pass 2: Clean light-grey highway & muted side-street strokes
	for (const FNZMiniRoad& Road : MiniRoads)
	{
		if (!Road.Bounds.Intersect(ViewBox)) continue;
		const float WFill = (Road.bIsHighway ? 3.8f : 2.1f) * S;
		const FLinearColor FCol = Road.bIsHighway
			? FLinearColor(0.86f, 0.90f, 0.95f, 0.94f)
			: FLinearColor(0.50f, 0.56f, 0.64f, 0.72f);
		for (int32 i = 0; i + 1 < Road.PointsCm.Num(); ++i)
		{
			FVector2D A = WorldToMap(Road.PointsCm[i]);
			FVector2D B = WorldToMap(Road.PointsCm[i + 1]);
			if (ClipSeg(A, B)) DrawThickSegment(Canvas, A, B, WFill, FCol);
		}
	}

	// Subtle forward view-cone wedge ahead of player cursor
	DrawFilledTri(Canvas,
		FVector2D(MapCX, MapCY),
		FVector2D(MapCX - 22.f * S, MapCY - 38.f * S),
		FVector2D(MapCX + 22.f * S, MapCY - 38.f * S),
		FLinearColor(0.85f, 0.92f, 1.0f, 0.12f));

	// Crisp filled automotive player arrow (dark outline + luminous white chevron — ZERO neon pink!)
	DrawFilledTri(Canvas, FVector2D(MapCX, MapCY - 11.5f * S), FVector2D(MapCX - 8.5f * S, MapCY + 9.0f * S), FVector2D(MapCX, MapCY + 4.5f * S), FLinearColor(0.02f, 0.025f, 0.035f, 0.92f));
	DrawFilledTri(Canvas, FVector2D(MapCX, MapCY - 11.5f * S), FVector2D(MapCX, MapCY + 4.5f * S), FVector2D(MapCX + 8.5f * S, MapCY + 9.0f * S), FLinearColor(0.02f, 0.025f, 0.035f, 0.92f));
	DrawFilledTri(Canvas, FVector2D(MapCX, MapCY - 9.0f * S), FVector2D(MapCX - 6.5f * S, MapCY + 7.0f * S), FVector2D(MapCX, MapCY + 3.2f * S), FLinearColor(0.98f, 0.99f, 1.0f, 1.0f));
	DrawFilledTri(Canvas, FVector2D(MapCX, MapCY - 9.0f * S), FVector2D(MapCX, MapCY + 3.2f * S), FVector2D(MapCX + 6.5f * S, MapCY + 7.0f * S), FLinearColor(0.84f, 0.88f, 0.94f, 1.0f));

	// Thin crisp satin frame border around navigation radar
	const FLinearColor FrameCol(0.88f, 0.92f, 0.96f, 0.42f);
	DrawRect(FrameCol, MapL, MapT, MapW, 1.5f * S);
	DrawRect(FrameCol, MapL, MapT + MapH - 1.5f * S, MapW, 1.5f * S);
	DrawRect(FrameCol, MapL, MapT, 1.5f * S, MapH);
	DrawRect(FrameCol, MapL + MapW - 1.5f * S, MapT, 1.5f * S, MapH);
	// Subtle bright accent bar along bottom-left corner
	DrawRect(FLinearColor(0.95f, 0.97f, 1.0f, 0.85f), MapL, MapT + MapH - 2.5f * S, 42.f * S, 2.5f * S);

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
