#pragma once

#include "CoreMinimal.h"
#include "GameFramework/HUD.h"
#include "NZHorizonHUD.generated.h"

class UTexture2D;

struct FNZMiniRoad
{
	TArray<FVector2D> PointsCm;
	FBox2D Bounds;
	uint8 Tier = 0; // 0 = Residential, 1 = Tertiary, 2 = Highway/Secondary
	bool bClosedLoop = false;
};

UCLASS()
class NZDRIVE_API ANZHorizonHUD : public AHUD
{
	GENERATED_BODY()

public:
	virtual void BeginPlay() override;
	virtual void DrawHUD() override;

private:
	void LoadMiniMapRoads();
	TArray<FNZMiniRoad> MiniRoads;

	UPROPERTY()
	TObjectPtr<UTexture2D> TachDialTex;

	UPROPERTY()
	TObjectPtr<UTexture2D> RadarDiscTex;

	UPROPERTY()
	TObjectPtr<UTexture2D> WorldMapTex;
};
