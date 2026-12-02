#pragma once

#include "CoreMinimal.h"
#include "NZVehicleData.generated.h"

UENUM(BlueprintType)
enum class ENZDrivetrain : uint8
{
	RWD,
	AWD
};

USTRUCT(BlueprintType)
struct FNZPaintOption
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FString Name;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FLinearColor Color = FLinearColor::Red;
};

USTRUCT(BlueprintType)
struct FNZCarSpec
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FString Id;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	int32 Year = 2024;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FString Make;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FString Model;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FString Category;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	int32 PIRating = 800;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	float Horsepower = 400.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	float PeakTorqueNm = 480.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	float MassKg = 1480.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	float RedlineRPM = 8000.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	float TopSpeedKph = 290.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	ENZDrivetrain Drivetrain = ENZDrivetrain::RWD;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	float FrontTorqueRatio = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	float SuspensionMaxDropCm = 12.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	float TireFrictionScale = 2.8f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	FString MeshAssetPath;

	UPROPERTY(EditAnywhere, BlueprintReadWrite)
	TArray<FNZPaintOption> Paints;

	FString DisplayName() const
	{
		return FString::Printf(TEXT("%d %s %s"), Year, *Make, *Model);
	}
};

class NZDRIVE_API FNZCarCatalog
{
public:
	static const TArray<FNZCarSpec>& GetAllCars();
};
