// NZ-Drive vegetation and ground-cover helpers (owner: vegetation agent).
// Python front end: Content/Python/nz_vegetation.py. Editor-only functions return null/false in game builds.
#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "NZVegetationLibrary.generated.h"

class UStaticMesh;
class USkeletalMesh;
class ULandscapeGrassType;
class UMaterialExpression;
class UMaterialExpressionLandscapeGrassOutput;
class UMaterialInterface;

/** One grass variety for UNZVegetationLibrary::ConfigureGrassType (densities per 10 m^2, distances in cm). */
USTRUCT(BlueprintType)
struct FNZGrassVarietySpec
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") TObjectPtr<UStaticMesh> Mesh = nullptr;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") float Density = 10.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") int32 StartCullCm = 3000;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") int32 EndCullCm = 5000;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") float MinScaleXY = 0.8f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") float MaxScaleXY = 1.2f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") float MinScaleZ = 0.8f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") float MaxScaleZ = 1.2f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") float AllowedDensityMin = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") float AllowedDensityMax = 1.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") bool bUseGrid = true;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") float Jitter = 1.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") bool bAlignToSurface = true;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") bool bCastShadow = false;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "NZVegetation") bool bWeightAttenuatesMaxScale = true;
};

UCLASS()
class NZDRIVE_API UNZVegetationLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** Static Nanite-assembly copy of a skeletal Nanite assembly (Quixel Megaplants) in its reference pose:
	 *  base geometry from the skeletal LOD0 mesh description, every assembly node resolved to mesh space through
	 *  the reference skeleton, same material list. The result is an ordinary static mesh that instanced static mesh
	 *  components (and the World Partition instancing HLOD builder) can use. Not saved; save from Python. */
	UFUNCTION(BlueprintCallable, Category = "NZVegetation")
	static UStaticMesh* MakeStaticFromSkeletalAssembly(USkeletalMesh* Source, const FString& PackagePath, const FString& AssetName, FString& OutReport);

	/** Build a static Nanite assembly: optional base mesh geometry (copied) plus instances of part meshes.
	 *  NodePart[i] indexes Parts; NodeTransforms[i] is mesh space. Materials: base materials, then each part's
	 *  materials (or PartMaterialOverride if set). Not saved; save from Python. */
	UFUNCTION(BlueprintCallable, Category = "NZVegetation")
	static UStaticMesh* BuildStaticAssembly(const FString& PackagePath, const FString& AssetName, UStaticMesh* BaseMesh,
		const TArray<UStaticMesh*>& Parts, const TArray<int32>& NodePart, const TArray<FTransform>& NodeTransforms,
		UMaterialInterface* PartMaterialOverride, FString& OutReport);

	/** Text description of a mesh's Nanite assembly (parts, nodes, transform spaces, bounds) for logs. */
	UFUNCTION(BlueprintCallable, Category = "NZVegetation")
	static FString DescribeMesh(UObject* Mesh);

	/** Replace the grass varieties of a landscape grass type. */
	UFUNCTION(BlueprintCallable, Category = "NZVegetation")
	static bool ConfigureGrassType(ULandscapeGrassType* GrassType, const TArray<FNZGrassVarietySpec>& Varieties);

	/** Set every input of a LandscapeGrassOutput node: one (name, grass type, density expression) per entry. */
	UFUNCTION(BlueprintCallable, Category = "NZVegetation")
	static bool SetGrassOutputs(UMaterialExpressionLandscapeGrassOutput* GrassOutput, const TArray<FName>& Names,
		const TArray<ULandscapeGrassType*>& GrassTypes, const TArray<UMaterialExpression*>& DensityExprs);
};
