#pragma once

#include "CoreMinimal.h"
#include "GameFramework/HUD.h"
#include "Fonts/SlateFontInfo.h"
#include "Fonts/CompositeFont.h"
#include "NZHorizonHUD.generated.h"

class UTexture2D;

/** A road the world spawns (roads_engineered.json), kept for the "which road am I on" lookup. */
struct FNZHudRoad
{
	TArray<FVector2D> PointsCm;
	FBox2D Bounds = FBox2D(ForceInit);
	FString Name;
	FString Ref;
	int32 SpeedLimitKph = 0;
	bool bClosedLoop = false;
};

/**
 * NZ-Drive driving HUD, drawn on the canvas.
 *
 * One visual system: two equal circles in the bottom corners of a 16:9 safe area, both with the
 * same soft shadow, glass fill and 1.5 px hairline rim. Left: heading-up minimap (baked map texture,
 * see scripts/generate_hud_map.py) with player marker and north marker, and a glass name plate on top
 * holding the NZ speed-limit sign, road name and locality. Right: one instrument holding rev arc with redline, gear, speed, units
 * and driver aids. All text is Barlow HUD (Content/HUD/Fonts, SIL OFL) rasterised at the final pixel
 * size, and every shape edge is anti-aliased with a 1 px alpha feather.
 */
UCLASS()
class NZDRIVE_API ANZHorizonHUD : public AHUD
{
	GENERATED_BODY()

public:
	virtual void BeginPlay() override;
	virtual void DrawHUD() override;

private:
	enum class EFace : uint8 { Medium, SemiBold, CondMedium, CondSemiBold };
	enum class EAlign : uint8 { Left, Center, Right };

	void LoadRoads();
	void UpdateLocation(const FVector2D& CarXY);

	// --- type
	FSlateFontInfo MakeFont(EFace Face, float PixelSize) const;
	float MeasureText(const FString& Text, const FSlateFontInfo& Font, float Tracking) const;
	float DrawTextAt(const FString& Text, float X, float BaselineY, EFace Face, float PixelSize, const FLinearColor& Color,
		EAlign Align = EAlign::Left, float Tracking = 0.f, bool bShadow = true);

	// --- anti-aliased primitives (angles in degrees, clockwise from 12 o'clock)
	void DrawBand(float CX, float CY, float R0, float R1, float A0, float A1, const FLinearColor& Color, bool bFeatherInner = true, bool bFeatherOuter = true, bool bFeatherEnds = true);
	void DrawRadialGradient(float CX, float CY, float R0, float R1, const FLinearColor& C0, const FLinearColor& C1);
	void DrawPolygonAA(const TArray<FVector2D>& Pts, const FLinearColor& Color, bool bConvex);
	void DrawRoundedRect(float X, float Y, float W, float H, float Radius, const FLinearColor& Fill, float FeatherPx = -1.f);
	void DrawRoundedRectStroke(float X, float Y, float W, float H, float Radius, float Stroke, const FLinearColor& Color);
	void DrawLineAA(const FVector2D& A, const FVector2D& B, float Width, const FLinearColor& Color);
	void DrawGlassCircle(float CX, float CY, float R, float FillAlpha);
	void DrawRim(float CX, float CY, float R);

	// --- widgets
	void DrawMiniMap(class ANZChaosVehiclePawn* Car, float CX, float CY, float R, float SpeedKph);
	void DrawSpeedSign(float X, float Y, float R, int32 Limit);
	void DrawRoadLabel(float MapCX, float MapTopY, float MinLeft);
	void DrawInstrument(float CX, float CY, float R, float SpeedKph, int32 Gear, float RPM, float RedlineRPM);
	void DrawPanels(class ANZChaosVehiclePawn* Car, class ANZHorizonGameMode* GM);

	TArray<FNZHudRoad> Roads;
	int32 CurrentRoad = INDEX_NONE;
	FString CurrentLocality;
	double NextLookupTime = 0.0;

	float S = 1.f; // UI scale (1 at 1920x1080)
	float MapZoom = 0.f;  // smoothed map scale, cm per pixel at 1080p
	float RpmShown = 0.f; // smoothed rev reading
	FString FontDir;

	UPROPERTY()
	TObjectPtr<UTexture2D> MapTex;

	/** Transient runtime fonts wrapping the bundled Barlow HUD TTFs (Medium, SemiBold, Cond Medium, Cond SemiBold). */
	UPROPERTY(Transient)
	TArray<TObjectPtr<class UFont>> FaceFonts;
};
