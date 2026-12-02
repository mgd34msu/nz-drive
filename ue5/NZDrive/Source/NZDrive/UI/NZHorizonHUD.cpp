#include "UI/NZHorizonHUD.h"
#include "Vehicles/NZChaosVehiclePawn.h"
#include "Vehicles/NZVehicleData.h"
#include "Gameplay/NZHorizonGameMode.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

static void DrawArc(UCanvas* Canvas, float CX, float CY, float Radius, float StartDeg, float EndDeg, int32 Segs, float Thickness, FLinearColor Color)
{
	for (int32 i = 0; i < Segs; ++i)
	{
		const float A0 = FMath::DegreesToRadians(FMath::Lerp(StartDeg, EndDeg, static_cast<float>(i) / Segs));
		const float A1 = FMath::DegreesToRadians(FMath::Lerp(StartDeg, EndDeg, static_cast<float>(i + 1) / Segs));
		const FVector2D P0(CX + FMath::Cos(A0) * Radius, CY + FMath::Sin(A0) * Radius);
		const FVector2D P1(CX + FMath::Cos(A1) * Radius, CY + FMath::Sin(A1) * Radius);
		Canvas->K2_DrawLine(P0, P1, Thickness, Color);
	}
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
		if (Kind != TEXT("Highway") && Kind != TEXT("Secondary") && Kind != TEXT("Tertiary")) continue;

		const TArray<TSharedPtr<FJsonValue>>* PtsJson = nullptr;
		if (!Obj->TryGetArrayField(TEXT("points_cm"), PtsJson) || !PtsJson || PtsJson->Num() < 2) continue;

		FNZMiniRoad Road;
		Road.bIsHighway = (Kind == TEXT("Highway"));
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
		// Always include final endpoint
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
	UE_LOG(LogTemp, Log, TEXT("[NZHorizonHUD] Loaded %d 1:1 GPS road ribbons for Forza circular minimap!"), MiniRoads.Num());
}

void ANZHorizonHUD::DrawHUD()
{
	Super::DrawHUD();
	if (!Canvas || !GEngine) return;

	ANZChaosVehiclePawn* Car = Cast<ANZChaosVehiclePawn>(GetOwningPawn());
	ANZHorizonGameMode* GM = Cast<ANZHorizonGameMode>(UGameplayStatics::GetGameMode(this));
	if (!Car || !GM) return;

	UFont* Font = GEngine->GetLargeFont();
	UFont* SmallFont = GEngine->GetSmallFont();
	const float W = Canvas->ClipX;
	const float H = Canvas->ClipY;

	// Photo mode: completely clean unobstructed viewport except subtle bottom hint
	if (GM->bPhotoModeActive)
	{
		DrawText(TEXT("PHOTO MODE   |   P: EXIT   T: TIME OF DAY"), FLinearColor(1, 1, 1, 0.85f), 36.f, H - 36.f, SmallFont, 1.15f);
		return;
	}

	const FNZCarSpec& Spec = Car->GetActiveCarSpec();
	const float SpeedKph = Car->GetSpeedKph();
	const float RPM = Car->GetEngineRPM();
	const int32 Gear = Car->GetCurrentGear();

	// === FORZA HORIZON 5/6 MINIMALIST HUD: KEEP THE SKY & MOUNTAINS 100% UNCLUTTERED! ===

	// 1. Fleeting center-top Skill Chain or Event notification (NO chunky grey box!)
	if (GM->ChainPoints > 35.0f)
	{
		const FString ChainTxt = FString::Printf(TEXT("%s   %.0f   x%.1f"), *GM->ChainLabel, GM->ChainPoints, GM->ChainMultiplier);
		float TW = 0.f, TH = 0.f;
		GetTextSize(ChainTxt, TW, TH, Font, 1.15f);
		const float CX = (W - TW) * 0.5f;
		DrawText(ChainTxt, FLinearColor(0.f, 0.f, 0.f, 0.55f), CX + 2.f, 44.f, Font, 1.15f);
		DrawText(ChainTxt, FLinearColor(1.0f, 0.86f, 0.28f, 1.0f), CX, 42.f, Font, 1.15f);
	}
	else if (GM->BannerTimer > 0.0f && GM->BannerTimer < 4.5f)
	{
		const float Alpha = FMath::Clamp(GM->BannerTimer, 0.0f, 1.0f);
		float TW = 0.f, TH = 0.f;
		GetTextSize(GM->BannerTitle, TW, TH, Font, 1.1f);
		const float CX = (W - TW) * 0.5f;
		DrawText(GM->BannerTitle, FLinearColor(0.f, 0.f, 0.f, 0.55f * Alpha), CX + 2.f, 40.f, Font, 1.1f);
		DrawText(GM->BannerTitle, FLinearColor(1.f, 1.f, 1.f, Alpha), CX, 38.f, Font, 1.1f);
		float SW = 0.f, SH = 0.f;
		GetTextSize(GM->BannerSubtitle, SW, SH, SmallFont, 1.05f);
		DrawText(GM->BannerSubtitle, FLinearColor(0.9f, 0.94f, 1.f, 0.88f * Alpha), (W - SW) * 0.5f, 66.f, SmallFont, 1.05f);
	}

	// 2. Bottom-Right Sleek Forza Horizon Circular Tachometer & Digital Speedometer
	const float TachX = W - 118.f;
	const float TachY = H - 112.f;
	const float TachR = 76.f;
	const float StartAngle = 135.f;
	const float SweepAngle = 255.f;

	DrawArc(Canvas, TachX, TachY, TachR, StartAngle, StartAngle + SweepAngle, 36, 7.0f, FLinearColor(0.05f, 0.07f, 0.10f, 0.56f));
	DrawArc(Canvas, TachX, TachY, TachR, StartAngle + SweepAngle * 0.82f, StartAngle + SweepAngle, 10, 7.0f, FLinearColor(0.95f, 0.12f, 0.18f, 0.72f));
	const float RpmFrac = FMath::Clamp(RPM / FMath::Max(Spec.RedlineRPM, 1000.f), 0.0f, 1.0f);
	const FLinearColor RpmCol = (RpmFrac > 0.84f) ? FLinearColor(1.0f, 0.14f, 0.22f, 1.0f) : FLinearColor(0.98f, 0.99f, 1.0f, 0.98f);
	if (RpmFrac > 0.01f)
	{
		DrawArc(Canvas, TachX, TachY, TachR, StartAngle, StartAngle + SweepAngle * RpmFrac, 32, 7.5f, RpmCol);
	}

	const FString SpdStr = FString::Printf(TEXT("%d"), FMath::RoundToInt(SpeedKph));
	float SpdW = 0.f, SpdH = 0.f;
	GetTextSize(SpdStr, SpdW, SpdH, Font, 2.25f);
	DrawText(SpdStr, FLinearColor(0.f, 0.f, 0.f, 0.55f), TachX - SpdW * 0.5f + 2.f, TachY - 26.f, Font, 2.25f);
	DrawText(SpdStr, FLinearColor::White, TachX - SpdW * 0.5f, TachY - 28.f, Font, 2.25f);
	DrawText(TEXT("KM/H"), FLinearColor(0.85f, 0.90f, 0.96f, 0.82f), TachX - 18.f, TachY + 20.f, SmallFont, 0.95f);

	const FString GearStr = (Gear < 0) ? TEXT("R") : (Gear == 0 ? TEXT("N") : FString::FromInt(Gear));
	DrawArc(Canvas, TachX + 50.f, TachY + 46.f, 17.f, 0.f, 360.f, 20, 3.0f, FLinearColor(1.0f, 0.16f, 0.48f, 0.95f));
	DrawText(GearStr, FLinearColor::White, TachX + 44.f, TachY + 34.f, Font, 1.15f);

	const FString AssistStr = FString::Printf(TEXT("%s  SPORT  |  %s"),
		Car->bABSEnabled ? TEXT("ABS") : TEXT("   "),
		*Spec.DisplayName());
	float AW = 0.f, AH = 0.f;
	GetTextSize(AssistStr, AW, AH, SmallFont, 0.95f);
	DrawText(AssistStr, FLinearColor(0.f, 0.f, 0.f, 0.5f), W - AW - 27.f, H - 23.f, SmallFont, 0.95f);
	DrawText(AssistStr, FLinearColor(0.92f, 0.95f, 1.0f, 0.85f), W - AW - 28.f, H - 24.f, SmallFont, 0.95f);

	// 3. Bottom-Left Live 1:1 Rotating Forza Horizon GPS Road Minimap!
	const float MapX = 104.f;
	const float MapY = H - 108.f;
	const float MapR = 72.f;
	const float ViewRangeCm = 46000.0f; // 460m live GPS radar radius
	const float CmToPx = (MapR - 6.0f) / ViewRangeCm;

	// Sleek dark translucent GPS disc backdrop (drawn as dense concentric bands so zero external texture needed)
	for (float r = 4.0f; r <= MapR; r += 5.5f)
	{
		DrawArc(Canvas, MapX, MapY, r, 0.f, 360.f, 32, 6.2f, FLinearColor(0.04f, 0.07f, 0.11f, 0.56f));
	}

	const FVector CarLoc = Car->GetActorLocation();
	const FVector2D CarXY(CarLoc.X, CarLoc.Y);
	const FVector Fwd3 = Car->GetActorForwardVector();
	const FVector2D Fwd2D = FVector2D(Fwd3.X, Fwd3.Y).GetSafeNormal();
	const FVector2D Right2D(-Fwd2D.Y, Fwd2D.X); // UE5 left-handed XY: +Right is (-Fwd.Y, +Fwd.X)
	const FBox2D ViewBox(CarXY - FVector2D(ViewRangeCm * 1.15f), CarXY + FVector2D(ViewRangeCm * 1.15f));
	const float ClipR = MapR - 5.0f;
	const float ClipRSq = ClipR * ClipR;

	auto WorldToMap = [&](const FVector2D& Pt) -> FVector2D
	{
		const FVector2D Delta = Pt - CarXY;
		const float LocalRight = FVector2D::DotProduct(Delta, Right2D);
		const float LocalFwd = FVector2D::DotProduct(Delta, Fwd2D);
		return FVector2D(MapX + LocalRight * CmToPx, MapY - LocalFwd * CmToPx);
	};

	// First pass: dark outer road casing for crisp Forza Horizon GPS contrast
	for (const FNZMiniRoad& Road : MiniRoads)
	{
		if (!Road.Bounds.Intersect(ViewBox)) continue;
		const float CaseThick = Road.bIsHighway ? 6.4f : 4.2f;
		const FLinearColor CaseCol(0.02f, 0.04f, 0.07f, 0.85f);
		for (int32 i = 0; i + 1 < Road.PointsCm.Num(); ++i)
		{
			FVector2D A = WorldToMap(Road.PointsCm[i]);
			FVector2D B = WorldToMap(Road.PointsCm[i + 1]);
			const FVector2D DA = A - FVector2D(MapX, MapY);
			const FVector2D DB = B - FVector2D(MapX, MapY);
			const float DAsq = DA.SizeSquared();
			const float DBsq = DB.SizeSquared();
			if (DAsq > ClipRSq && DBsq > ClipRSq) continue;
			if (DAsq > ClipRSq) A = FVector2D(MapX, MapY) + DA.GetSafeNormal() * ClipR;
			if (DBsq > ClipRSq) B = FVector2D(MapX, MapY) + DB.GetSafeNormal() * ClipR;
			Canvas->K2_DrawLine(A, B, CaseThick, CaseCol);
		}
	}

	// Second pass: crisp luminous GPS highway ribbons
	for (const FNZMiniRoad& Road : MiniRoads)
	{
		if (!Road.Bounds.Intersect(ViewBox)) continue;
		const float Thick = Road.bIsHighway ? 3.8f : 2.2f;
		const FLinearColor RoadCol = Road.bIsHighway
			? FLinearColor(0.95f, 0.97f, 1.0f, 0.96f)
			: FLinearColor(0.66f, 0.74f, 0.82f, 0.78f);

		for (int32 i = 0; i + 1 < Road.PointsCm.Num(); ++i)
		{
			FVector2D A = WorldToMap(Road.PointsCm[i]);
			FVector2D B = WorldToMap(Road.PointsCm[i + 1]);
			const FVector2D DA = A - FVector2D(MapX, MapY);
			const FVector2D DB = B - FVector2D(MapX, MapY);
			const float DAsq = DA.SizeSquared();
			const float DBsq = DB.SizeSquared();
			if (DAsq > ClipRSq && DBsq > ClipRSq) continue;
			if (DAsq > ClipRSq) A = FVector2D(MapX, MapY) + DA.GetSafeNormal() * ClipR;
			if (DBsq > ClipRSq) B = FVector2D(MapX, MapY) + DB.GetSafeNormal() * ClipR;
			Canvas->K2_DrawLine(A, B, Thick, RoadCol);
		}
	}

	// Crisp dual-ring Forza GPS outer bezel
	DrawArc(Canvas, MapX, MapY, MapR + 1.8f, 0.f, 360.f, 44, 3.0f, FLinearColor(0.02f, 0.04f, 0.07f, 0.72f));
	DrawArc(Canvas, MapX, MapY, MapR, 0.f, 360.f, 44, 2.2f, FLinearColor(1.0f, 1.0f, 1.0f, 0.82f));
	// Bright magenta Forza player chevron with crisp dark outline at center
	Canvas->K2_DrawLine(FVector2D(MapX, MapY - 10.f), FVector2D(MapX - 7.f, MapY + 8.f), 4.6f, FLinearColor(0.02f, 0.03f, 0.05f, 0.85f));
	Canvas->K2_DrawLine(FVector2D(MapX, MapY - 10.f), FVector2D(MapX + 7.f, MapY + 8.f), 4.6f, FLinearColor(0.02f, 0.03f, 0.05f, 0.85f));
	Canvas->K2_DrawLine(FVector2D(MapX, MapY - 9.f), FVector2D(MapX - 6.f, MapY + 7.f), 2.8f, FLinearColor(1.0f, 0.16f, 0.48f, 1.0f));
	Canvas->K2_DrawLine(FVector2D(MapX, MapY - 9.f), FVector2D(MapX + 6.f, MapY + 7.f), 2.8f, FLinearColor(1.0f, 0.16f, 0.48f, 1.0f));
	// North marker rotating cleanly with car heading
	const float YawRad = FMath::DegreesToRadians(-Car->GetActorRotation().Yaw - 90.0f);
	const float NX = MapX + FMath::Cos(YawRad) * (MapR - 13.f) - 4.f;
	const float NY = MapY + FMath::Sin(YawRad) * (MapR - 13.f) - 7.f;
	DrawText(TEXT("N"), FLinearColor(0.f, 0.f, 0.f, 0.70f), NX + 1.f, NY + 1.f, SmallFont, 1.0f);
	DrawText(TEXT("N"), FLinearColor(1.0f, 0.32f, 0.44f, 1.0f), NX, NY, SmallFont, 1.0f);

	// Subtle real-world ASL elevation readout tucked cleanly under the GPS circle
	const FString AltStr = FString::Printf(TEXT("ELEV %dM ASL"), static_cast<int32>(FMath::RoundToInt(CarLoc.Z * 0.01)));
	DrawText(AltStr, FLinearColor(0.f, 0.f, 0.f, 0.58f), MapX - 41.f, MapY + MapR + 9.f, SmallFont, 0.90f);
	DrawText(AltStr, FLinearColor(0.90f, 0.94f, 1.0f, 0.88f), MapX - 42.f, MapY + MapR + 8.f, SmallFont, 0.90f);

	// 4. Optional Interactive Garage (G) & Fast Travel (M) Overlays
	if (GM->bGarageOpen)
	{
		const float PX = 42.f, PY = 92.f, PW = 380.f, PH = 270.f;
		DrawRect(FLinearColor(0.04f, 0.06f, 0.10f, 0.84f), PX, PY, PW, PH);
		DrawText(TEXT("HORIZON GARAGE   ([ / ] SWAP  |  C PAINT)"), FLinearColor(1.0f, 0.16f, 0.48f, 1.0f), PX + 16.f, PY + 14.f, SmallFont, 1.05f);
		const TArray<FNZCarSpec>& AllCars = FNZCarCatalog::GetAllCars();
		for (int32 i = 0; i < AllCars.Num(); ++i)
		{
			const bool bSel = (i == Car->ActiveCarIndex);
			const TCHAR* Prefix = bSel ? TEXT(">") : TEXT(" ");
			const FLinearColor Col = bSel ? FLinearColor(1.0f, 0.90f, 0.35f, 1.0f) : FLinearColor(0.88f, 0.92f, 0.96f, 0.85f);
			const FString Row = FString::Printf(TEXT("%s %s  (PI %d | %.0f HP)"), Prefix, *AllCars[i].DisplayName(), AllCars[i].PIRating, AllCars[i].Horsepower);
			DrawText(Row, Col, PX + 16.f, PY + 44.f + i * 24.f, SmallFont, 1.0f);
		}
	}
	else if (GM->bFastTravelOpen)
	{
		const float PX = 42.f, PY = 92.f, PW = 420.f, PH = 260.f;
		DrawRect(FLinearColor(0.04f, 0.06f, 0.10f, 0.84f), PX, PY, PW, PH);
		DrawText(TEXT("QUEENSTOWN FAST TRAVEL   (M: CLOSE)"), FLinearColor(0.32f, 0.82f, 1.0f, 1.0f), PX + 16.f, PY + 14.f, SmallFont, 1.05f);
		for (int32 i = 0; i < GM->SpawnSpots.Num(); ++i)
		{
			const FString Row = FString::Printf(TEXT("[%d]  %s"), i + 1, *GM->SpawnSpots[i].Name);
			DrawText(Row, FLinearColor(0.92f, 0.95f, 1.0f, 0.90f), PX + 16.f, PY + 44.f + i * 26.f, SmallFont, 1.0f);
		}
	}
}
