#include "World/NZLandscapeBuilder.h"
#include "Landscape.h"
#include "LandscapeGrassType.h"
#include "LandscapeInfo.h"
#include "LandscapeSubsystem.h"
#include "LandscapeEditTypes.h"
#if WITH_EDITOR
#include "AssetCompilingManager.h"
#endif
#include "Materials/MaterialExpression.h"
#include "Materials/MaterialExpressionLandscapeGrassOutput.h"
#include "IImageWrapper.h"
#include "IImageWrapperModule.h"
#include "Modules/ModuleManager.h"
#include "Misc/FileHelper.h"
#include "Engine/World.h"
#include "Engine/StaticMesh.h"
#include "Engine/SkeletalMesh.h"
#include "Components/HierarchicalInstancedStaticMeshComponent.h"
#include "Components/InstancedSkinnedMeshComponent.h"
#include "Components/SkyLightComponent.h"
#include "Components/ReflectionCaptureComponent.h"

ALandscape* UNZLandscapeBuilder::ImportHeightmap16Bit(
	UObject* WorldContextObject,
	const FString& HeightmapPngPath,
	FVector LocationCm,
	FVector Scale,
	UMaterialInterface* LandscapeMaterial)
{
#if WITH_EDITOR
	if (!WorldContextObject) return nullptr;
	UWorld* World = WorldContextObject->GetWorld();
	if (!World) return nullptr;

	TArray<uint8> CompressedBytes;
	if (!FFileHelper::LoadFileToArray(CompressedBytes, *HeightmapPngPath))
	{
		UE_LOG(LogTemp, Error, TEXT("[NZLandscapeBuilder] Failed to read heightmap file: %s"), *HeightmapPngPath);
		return nullptr;
	}

	IImageWrapperModule& ImgMod = FModuleManager::LoadModuleChecked<IImageWrapperModule>(FName("ImageWrapper"));
	TSharedPtr<IImageWrapper> Wrapper = ImgMod.CreateImageWrapper(EImageFormat::PNG);
	if (!Wrapper.IsValid() || !Wrapper->SetCompressed(CompressedBytes.GetData(), CompressedBytes.Num()))
	{
		UE_LOG(LogTemp, Error, TEXT("[NZLandscapeBuilder] Invalid PNG heightmap: %s"), *HeightmapPngPath);
		return nullptr;
	}

	const int32 Width = Wrapper->GetWidth();
	const int32 Height = Wrapper->GetHeight();
	TArray64<uint8> RawBytes;
	if (!Wrapper->GetRaw(ERGBFormat::Gray, 16, RawBytes) || RawBytes.Num() != static_cast<int64>(Width) * Height * 2)
	{
		UE_LOG(LogTemp, Error, TEXT("[NZLandscapeBuilder] Failed to decode 16-bit grayscale PNG (%dx%d)"), Width, Height);
		return nullptr;
	}

	TArray<uint16> Heights;
	Heights.SetNumUninitialized(Width * Height);
	FMemory::Memcpy(Heights.GetData(), RawBytes.GetData(), Heights.Num() * sizeof(uint16));

	const int32 NumSubsections = 2;
	const int32 SubsectionQuads = 63;
	const float HalfX = (Width - 1) * Scale.X * 0.5f;
	const float HalfY = (Height - 1) * Scale.Y * 0.5f;

	FActorSpawnParameters SpawnParams;
	ALandscape* Landscape = World->SpawnActor<ALandscape>(ALandscape::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
	if (!Landscape) return nullptr;

	Landscape->SetActorLabel(TEXT("Landscape_Queenstown_Remarkables"));
	Landscape->SetActorLocationAndRotation(FVector(LocationCm.X - HalfX, LocationCm.Y - HalfY, LocationCm.Z), FRotator::ZeroRotator);
	Landscape->SetActorScale3D(Scale);
	if (LandscapeMaterial)
	{
		Landscape->LandscapeMaterial = LandscapeMaterial;
	}

	TMap<FGuid, TArray<uint16>> ImportHeightData;
	ImportHeightData.Add(FGuid(), MoveTemp(Heights));
	TMap<FGuid, TArray<FLandscapeImportLayerInfo>> ImportLayers;
	ImportLayers.Add(FGuid(), TArray<FLandscapeImportLayerInfo>());

	Landscape->Import(
		FGuid::NewGuid(),
		0, 0,
		Width - 1, Height - 1,
		NumSubsections,
		SubsectionQuads,
		ImportHeightData,
		*HeightmapPngPath,
		ImportLayers,
		ELandscapeImportAlphamapType::Additive,
		TArrayView<const FLandscapeLayer>()
	);

	Landscape->SetActorLocationAndRotation(FVector(LocationCm.X - HalfX, LocationCm.Y - HalfY, LocationCm.Z), FRotator::ZeroRotator);
	Landscape->SetActorScale3D(Scale);
	Landscape->StaticLightingLOD = 0;
	Landscape->PostEditChange();

	// CRITICAL: Wait for M_NZ_Landscape shaders to finish compiling, then synchronously force-bake GPU LandscapeGrassMaps!
	FAssetCompilingManager::Get().FinishAllCompilation();
	if (ULandscapeSubsystem* LSub = World->GetSubsystem<ULandscapeSubsystem>())
	{
		LSub->BuildGrassMaps(UE::Landscape::EBuildFlags::ForceRebuild | UE::Landscape::EBuildFlags::WriteFinalLog);
		UE_LOG(LogTemp, Display, TEXT("[NZLandscapeBuilder] Force-built synchronous GPU LandscapeGrassMaps for %d components!"), Landscape->LandscapeComponents.Num());
	}

	const FVector FinalScale = Landscape->GetActorScale3D();
	UE_LOG(LogTemp, Log, TEXT("[NZLandscapeBuilder] SUCCESS! %dx%d FinalScale=(%.2f, %.2f, %.2f)"),
		Width, Height, FinalScale.X, FinalScale.Y, FinalScale.Z);
	return Landscape;
#else
	return nullptr;
#endif
}

ALandscape* UNZLandscapeBuilder::ImportHeightmap16BitEx(
	UObject* WorldContextObject,
	const FString& HeightmapPngPath,
	FVector LocationCm,
	FVector Scale,
	UMaterialInterface* LandscapeMaterial,
	int32 SectionQuads,
	int32 NumSubsections,
	int32 CollisionMipLevel,
	bool bBuildGrassMaps,
	float LOD0ScreenSize,
	float LODDistributionSetting)
{
#if WITH_EDITOR
	if (!WorldContextObject) return nullptr;
	UWorld* World = WorldContextObject->GetWorld();
	if (!World) return nullptr;

	TArray<uint8> CompressedBytes;
	if (!FFileHelper::LoadFileToArray(CompressedBytes, *HeightmapPngPath))
	{
		UE_LOG(LogTemp, Error, TEXT("[NZLandscapeBuilder] Failed to read heightmap file: %s"), *HeightmapPngPath);
		return nullptr;
	}
	IImageWrapperModule& ImgMod = FModuleManager::LoadModuleChecked<IImageWrapperModule>(FName("ImageWrapper"));
	TSharedPtr<IImageWrapper> Wrapper = ImgMod.CreateImageWrapper(EImageFormat::PNG);
	if (!Wrapper.IsValid() || !Wrapper->SetCompressed(CompressedBytes.GetData(), CompressedBytes.Num()))
	{
		UE_LOG(LogTemp, Error, TEXT("[NZLandscapeBuilder] Invalid PNG heightmap: %s"), *HeightmapPngPath);
		return nullptr;
	}
	CompressedBytes.Empty();
	const int32 Width = Wrapper->GetWidth();
	const int32 Height = Wrapper->GetHeight();
	const int32 CompQuads = SectionQuads * NumSubsections;
	if (CompQuads <= 0 || (Width - 1) % CompQuads != 0 || (Height - 1) % CompQuads != 0)
	{
		UE_LOG(LogTemp, Error, TEXT("[NZLandscapeBuilder] %dx%d is not (N*%d+1) on both axes"), Width, Height, CompQuads);
		return nullptr;
	}
	TArray64<uint8> RawBytes;
	if (!Wrapper->GetRaw(ERGBFormat::Gray, 16, RawBytes) || RawBytes.Num() != static_cast<int64>(Width) * Height * 2)
	{
		UE_LOG(LogTemp, Error, TEXT("[NZLandscapeBuilder] Failed to decode 16-bit grayscale PNG (%dx%d)"), Width, Height);
		return nullptr;
	}
	Wrapper.Reset();
	TArray<uint16> Heights;
	Heights.SetNumUninitialized(Width * Height);
	FMemory::Memcpy(Heights.GetData(), RawBytes.GetData(), Heights.Num() * sizeof(uint16));
	RawBytes.Empty();

	const double HalfX = (Width - 1) * Scale.X * 0.5;
	const double HalfY = (Height - 1) * Scale.Y * 0.5;
	ALandscape* Landscape = World->SpawnActor<ALandscape>(ALandscape::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator);
	if (!Landscape) return nullptr;
	Landscape->SetActorLabel(TEXT("Landscape_Queenstown_LiDAR2m"));
	Landscape->SetActorLocationAndRotation(FVector(LocationCm.X - HalfX, LocationCm.Y - HalfY, LocationCm.Z), FRotator::ZeroRotator);
	Landscape->SetActorScale3D(Scale);
	if (LandscapeMaterial)
	{
		Landscape->LandscapeMaterial = LandscapeMaterial;
	}
	Landscape->CollisionMipLevel = FMath::Clamp(CollisionMipLevel, 0, 5);
	Landscape->SimpleCollisionMipLevel = FMath::Clamp(CollisionMipLevel, 0, 5);
	Landscape->LOD0ScreenSize = LOD0ScreenSize;
	Landscape->LODDistributionSetting = LODDistributionSetting;

	TMap<FGuid, TArray<uint16>> ImportHeightData;
	ImportHeightData.Add(FGuid(), MoveTemp(Heights));
	TMap<FGuid, TArray<FLandscapeImportLayerInfo>> ImportLayers;
	ImportLayers.Add(FGuid(), TArray<FLandscapeImportLayerInfo>());
	Landscape->Import(FGuid::NewGuid(), 0, 0, Width - 1, Height - 1, NumSubsections, SectionQuads, ImportHeightData,
		*HeightmapPngPath, ImportLayers, ELandscapeImportAlphamapType::Additive, TArrayView<const FLandscapeLayer>());
	Landscape->SetActorLocationAndRotation(FVector(LocationCm.X - HalfX, LocationCm.Y - HalfY, LocationCm.Z), FRotator::ZeroRotator);
	Landscape->SetActorScale3D(Scale);
	Landscape->StaticLightingLOD = 0;
	Landscape->PostEditChange();

	if (bBuildGrassMaps)
	{
		FAssetCompilingManager::Get().FinishAllCompilation();
		if (ULandscapeSubsystem* LSub = World->GetSubsystem<ULandscapeSubsystem>())
		{
			LSub->BuildGrassMaps(UE::Landscape::EBuildFlags::ForceRebuild | UE::Landscape::EBuildFlags::WriteFinalLog);
		}
	}
	UE_LOG(LogTemp, Log, TEXT("[NZLandscapeBuilder] SUCCESS (Ex) %dx%d comps=%d quads/comp=%d scale=(%.3f, %.3f, %.4f)"),
		Width, Height, Landscape->LandscapeComponents.Num(), CompQuads, Scale.X, Scale.Y, Scale.Z);
	return Landscape;
#else
	return nullptr;
#endif
}

void UNZLandscapeBuilder::ConfigureAlpineGrassType(
	ULandscapeGrassType* GrassType,
	const TArray<UStaticMesh*>& GrassMeshes,
	const TArray<UStaticMesh*>& WildflowerMeshes,
	const TArray<UStaticMesh*>& FernMeshes)
{
#if WITH_EDITOR
	if (!GrassType) return;
	GrassType->GrassVarieties.Empty();

	auto AddVariety = [&](UStaticMesh* Mesh, float DensityPer10m2, int32 StartCull, int32 EndCull, float MinS, float MaxS, float MinZ, float MaxZ)
	{
		if (!Mesh) return;
		FGrassVariety V;
		V.GrassMesh = Mesh;
		V.GrassDensity.Default = DensityPer10m2;
		V.GrassDensityQuality.Default = DensityPer10m2;
		V.bUseGrid = true;
		V.PlacementJitter = 0.94f;
		V.StartCullDistance.Default = StartCull;
		V.StartCullDistanceQuality.Default = StartCull;
		V.EndCullDistance.Default = EndCull;
		V.EndCullDistanceQuality.Default = EndCull;
		V.MinLOD = -1;
		// Require GrassMap weight >= 0.64 so meadows & slopes are densely carpeted while keeping asphalt 100% grass-free!
		V.AllowedDensityRange = FFloatInterval(0.64f, 1.0f);
		V.Scaling = EGrassScaling::LockXY;
		V.ScaleX = FFloatInterval(MinS, MaxS);
		V.ScaleZ = FFloatInterval(MinZ, MaxZ);
		V.RandomRotation = true;
		V.AlignToSurface = true;
		V.bUseLandscapeLightmap = false;
		V.bReceivesDecals = false;
		V.bCastDynamicShadow = false;
		V.bCastContactShadow = false;
		GrassType->GrassVarieties.Add(V);
	};

	// Dense continuous GPU LandscapeGrass meadow carpet out to 165m (eliminates bare green lawn between tussock drifts!)
	if (GrassMeshes.Num() >= 1)
	{
		AddVariety(GrassMeshes[0], 36.0f, 5500, 16500, 1.05f, 1.65f, 0.78f, 1.15f); // Upright Continuous Emerald Meadow Grass
	}
	if (GrassMeshes.Num() >= 2)
	{
		AddVariety(GrassMeshes[1], 6.5f, 5200, 14500, 0.90f, 1.45f, 0.78f, 1.22f); // Golden Otago Snow-Tussock Plumes
	}
	for (int32 i = 2; i < GrassMeshes.Num(); ++i)
	{
		AddVariety(GrassMeshes[i], 4.5f, 4400, 11200, 0.90f, 1.30f, 0.74f, 1.12f); // Photogrammetry Grass + Wildflowers
	}

	// Crisp white & gold alpine meadow wildflowers dotting the lush roadside verge
	const float FlowerEach = WildflowerMeshes.Num() > 0 ? FMath::Clamp(5.0f / WildflowerMeshes.Num(), 3.0f, 6.0f) : 0.0f;
	for (UStaticMesh* M : WildflowerMeshes)
	{
		AddVariety(M, FlowerEach, 4200, 11000, 0.85f, 1.25f, 0.78f, 1.15f);
	}

	GrassType->MarkPackageDirty();
	GrassType->PostEditChange();
	UE_LOG(LogTemp, Log, TEXT("[NZLandscapeBuilder] Configured GPU LandscapeGrassType with %d dense alpine varieties!"), GrassType->GrassVarieties.Num());
#endif
}

void UNZLandscapeBuilder::WireGrassOutput(
	UMaterialExpressionLandscapeGrassOutput* GrassOutput,
	ULandscapeGrassType* GrassType,
	UMaterialExpression* DensityExpr)
{
#if WITH_EDITOR
	if (!GrassOutput || !GrassType || !DensityExpr) return;
	GrassOutput->GrassTypes.Empty();
	FGrassInput Input(FName(TEXT("AlpineMeadow")));
	Input.GrassType = GrassType;
	Input.Input.Connect(0, DensityExpr);
	GrassOutput->GrassTypes.Add(Input);
#endif
}

// ---- Roads agent (v55): road corridor registry for the roadside verge ----
namespace NZRoadCorridor55
{
	static TArray<FVector2D> Pts;
	static TArray<float> Clear;
}

void UNZLandscapeBuilder::SetRoadCorridor(const TArray<FVector>& CentrePointsCm, const TArray<float>& ClearHalfWidthsCm)
{
	NZRoadCorridor55::Pts.Reset();
	NZRoadCorridor55::Clear.Reset();
	const int32 N = FMath::Min(CentrePointsCm.Num(), ClearHalfWidthsCm.Num());
	for (int32 i = 0; i < N; ++i)
	{
		NZRoadCorridor55::Pts.Add(FVector2D(CentrePointsCm[i].X, CentrePointsCm[i].Y));
		NZRoadCorridor55::Clear.Add(ClearHalfWidthsCm[i]);
	}
	UE_LOG(LogTemp, Log, TEXT("[NZLandscapeBuilder] Road corridor registered: %d samples"), N);
}

int32 UNZLandscapeBuilder::PopulateAlpineBiome(
	UObject* WorldContextObject,
	const TArray<FVector>& FocusCentersCm,
	const TArray<FVector>& RoadExclusionPointsCm,
	float LakeElevCm,
	const TArray<UStaticMesh*>& GrassMeshes,
	const TArray<UStaticMesh*>& ShrubMeshes,
	const TArray<UStaticMesh*>& TreeMeshes,
	const TArray<UStaticMesh*>& BoulderMeshes)
{
#if WITH_EDITOR
	if (!WorldContextObject) return 0;
	UWorld* World = WorldContextObject->GetWorld();
	if (!World) return 0;

	// Build spatial hash grid (cell = 12m = 1200cm) for O(1) road-clearance checks so foliage NEVER clips tarmac!
	constexpr float CellSize = 1200.0f;
	TMap<FIntPoint, TArray<FVector2D>> RoadGrid;
	for (const FVector& RP : RoadExclusionPointsCm)
	{
		const FIntPoint Key(FMath::FloorToInt(RP.X / CellSize), FMath::FloorToInt(RP.Y / CellSize));
		RoadGrid.FindOrAdd(Key).Add(FVector2D(RP.X, RP.Y));
	}

	auto IsNearRoad = [&](float X, float Y, float MinDistCm) -> bool
	{
		const float MinDistSq = MinDistCm * MinDistCm;
		const int32 CX = FMath::FloorToInt(X / CellSize);
		const int32 CY = FMath::FloorToInt(Y / CellSize);
		const int32 RadCells = FMath::Max(1, FMath::CeilToInt(MinDistCm / CellSize));
		for (int32 DY = -RadCells; DY <= RadCells; ++DY)
		{
			for (int32 DX = -RadCells; DX <= RadCells; ++DX)
			{
				if (const TArray<FVector2D>* Bucket = RoadGrid.Find(FIntPoint(CX + DX, CY + DY)))
				{
					for (const FVector2D& P : *Bucket)
					{
						const float dX = X - P.X;
						const float dY = Y - P.Y;
						if (dX * dX + dY * dY < MinDistSq)
						{
							return true;
						}
					}
				}
			}
		}
		return false;
	};

	// Spawn a single clean Biome Actor holding all HISM batches (GPU-instanced + serialized into .umap!)
	AActor* BiomeActor = World->SpawnActor<AActor>(AActor::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator);
	BiomeActor->SetActorLabel(TEXT("NZ_Alpine_Biome_HISM"));
	USceneComponent* Root = NewObject<USceneComponent>(BiomeActor, TEXT("BiomeRoot"));
	Root->CreationMethod = EComponentCreationMethod::Instance;
	Root->SetMobility(EComponentMobility::Static);
	BiomeActor->SetRootComponent(Root);
	BiomeActor->AddInstanceComponent(Root);
	Root->RegisterComponent();

	auto MakeHISM = [&](UStaticMesh* Mesh, const FString& Name, bool bCastShadow, int32 EndCullCm, bool bDisallowNaniteMesh) -> UHierarchicalInstancedStaticMeshComponent*
	{
		if (!Mesh) return nullptr;
		UHierarchicalInstancedStaticMeshComponent* HISM = NewObject<UHierarchicalInstancedStaticMeshComponent>(BiomeActor, *Name);
		HISM->CreationMethod = EComponentCreationMethod::Instance;
		HISM->SetMobility(EComponentMobility::Static);
		HISM->SetStaticMesh(Mesh);
		HISM->SetCastShadow(bCastShadow);
		HISM->bDisallowNanite = bDisallowNaniteMesh;
		HISM->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		HISM->InstanceStartCullDistance = static_cast<int32>(EndCullCm * 0.72f);
		HISM->InstanceEndCullDistance = EndCullCm;
		HISM->AttachToComponent(Root, FAttachmentTransformRules::KeepRelativeTransform);
		BiomeActor->AddInstanceComponent(HISM);
		HISM->RegisterComponent();
		return HISM;
	};

	TArray<UHierarchicalInstancedStaticMeshComponent*> GrassHISMs, ShrubHISMs, TreeHISMs, BoulderHISMs;
	// Lean roadside verge grass + Nanite-enabled boulders (keeps ALL 9 shots >= 32 FPS alongside baked GPU LandscapeGrass!)
	for (int32 i = 0; i < GrassMeshes.Num(); ++i)
		if (auto* C = MakeHISM(GrassMeshes[i], FString::Printf(TEXT("GrassHISM_%d"), i), false, 7200, true)) GrassHISMs.Add(C);
	for (int32 i = 0; i < ShrubMeshes.Num(); ++i)
		if (auto* C = MakeHISM(ShrubMeshes[i], FString::Printf(TEXT("ShrubHISM_%d"), i), false, 11000, true)) ShrubHISMs.Add(C);
	for (int32 i = 0; i < TreeMeshes.Num(); ++i)
		if (auto* C = MakeHISM(TreeMeshes[i], FString::Printf(TEXT("TreeHISM_%d"), i), true, 320000, false)) TreeHISMs.Add(C);
	for (int32 i = 0; i < BoulderMeshes.Num(); ++i)
		if (auto* C = MakeHISM(BoulderMeshes[i], FString::Printf(TEXT("BoulderHISM_%d"), i), true, 140000, false)) BoulderHISMs.Add(C);

	FRandomStream Rng(45031687);
	int32 TotalPlaced = 0;
	FCollisionQueryParams TraceParams(FName(TEXT("BiomeScatter")), false);

	auto TraceGround = [&](float X, float Y, FVector& OutLoc, FVector& OutNorm) -> bool
	{
		// Use LineTraceMultiByChannel so buried SM_RoadDeckBeveled embankments never block roadside verge grass placement!
		TArray<FHitResult> Hits;
		if (World->LineTraceMultiByChannel(Hits, FVector(X, Y, 260000.0f), FVector(X, Y, 15000.0f), ECC_WorldStatic, TraceParams))
		{
			for (const FHitResult& Hit : Hits)
			{
				if (Hit.GetActor() && Hit.GetActor()->IsA<ALandscape>())
				{
					OutLoc = Hit.ImpactPoint;
					OutNorm = Hit.ImpactNormal;
					return true;
				}
			}
		}
		return false;
	};

	auto PlaceCentered = [](UHierarchicalInstancedStaticMeshComponent* HISM, const FVector& GroundLoc, const FRotator& Rot, const FVector& Scale, float SinkZ)
	{
		FVector CenterOffset = FVector::ZeroVector;
		if (UStaticMesh* SM = HISM->GetStaticMesh())
		{
			const FVector C = SM->GetBoundingBox().GetCenter();
			CenterOffset = Rot.RotateVector(FVector(C.X * Scale.X, C.Y * Scale.Y, 0.0f));
		}
		HISM->AddInstance(FTransform(Rot, GroundLoc - CenterOffset - FVector(0.0f, 0.0f, SinkZ), Scale), true);
	};

	// Note: Dense continuous ground grass & wildflowers are now dynamically streamed EVERYWHERE across the 18.9km map
	// by UE5's native GPU ULandscapeGrassType (masked by road_mask.png)! Here we scatter organic Tree Groves,
	// Silver Ferns/Shrubs & Otago Schist Boulders with natural clustering instead of uniform grid-like clones!
	for (int32 cIdx = 0; cIdx < FocusCentersCm.Num(); ++cIdx)
	{
		const FVector Center = FocusCentersCm[cIdx];
		const bool bHero = (cIdx <= 2);

		// Lush NZ silver ferns & alpine shrubs clustered along highway verges & under trees (within 320m)
		const int32 ShrubAttempts = bHero ? 900 : 320;
		for (int32 i = 0; i < ShrubAttempts && ShrubHISMs.Num() > 0; ++i)
		{
			const float Ang = Rng.FRandRange(0.0f, TWO_PI);
			const float Rad = FMath::Sqrt(Rng.FRand()) * 32000.0f;
			const float X = Center.X + FMath::Cos(Ang) * Rad;
			const float Y = Center.Y + FMath::Sin(Ang) * Rad;
			if (IsNearRoad(X, Y, 1450.0f)) continue;

			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm + 110.0f || Loc.Z > 108000.0f || Norm.Z < 0.56f) continue;

			auto* HISM = ShrubHISMs[Rng.RandRange(0, ShrubHISMs.Num() - 1)];
			const float S = Rng.FRandRange(1.0f, 2.2f);
			PlaceCentered(HISM, Loc, FRotator(Rng.FRandRange(-5.f, 5.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-5.f, 5.f)), FVector(S), 8.0f);
			++TotalPlaced;
		}

		// Legacy horizontal alpha-card conifers RETIRED in favor of 100% 3D Nanite Voxel Quixel Megaplants!
		const int32 NumGroves = 0;
		for (int32 g = 0; g < NumGroves && TreeHISMs.Num() > 0; ++g)
		{
			const float GAng = Rng.FRandRange(0.0f, TWO_PI);
			const float GRad = FMath::Sqrt(Rng.FRand()) * 90000.0f;
			const float GX = Center.X + FMath::Cos(GAng) * GRad;
			const float GY = Center.Y + FMath::Sin(GAng) * GRad;

			const int32 TreesInGrove = Rng.RandRange(5, 11);
			for (int32 t = 0; t < TreesInGrove; ++t)
			{
				const float TAng = Rng.FRandRange(0.0f, TWO_PI);
				const float TRad = FMath::Sqrt(Rng.FRand()) * 3800.0f; // 38m tight organic grove cluster!
				const float X = GX + FMath::Cos(TAng) * TRad;
				const float Y = GY + FMath::Sin(TAng) * TRad;
				if (IsNearRoad(X, Y, 1750.0f)) continue;

				FVector Loc, Norm;
				if (!TraceGround(X, Y, Loc, Norm)) continue;
				if (Loc.Z < LakeElevCm + 220.0f || Loc.Z > 98000.0f || Norm.Z < 0.60f) continue;

				auto* HISM = TreeHISMs[Rng.RandRange(0, TreeHISMs.Num() - 1)];
				const float S = Rng.FRandRange(0.82f, 1.50f);
				const FVector ScaleVec(S * Rng.FRandRange(0.88f, 1.15f), S * Rng.FRandRange(0.88f, 1.15f), S * Rng.FRandRange(0.90f, 1.25f));
				HISM->AddInstance(FTransform(FRotator(Rng.FRandRange(-2.f, 2.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-2.f, 2.f)), Loc - FVector(0, 0, 32.0f), ScaleVec), true);
				++TotalPlaced;

				// Root 2 dark ferns/undergrowth shrubs right around foreground tree bases so trunks emerge naturally!
				if (bHero && ShrubHISMs.Num() > 0 && FVector::DistSquared2D(Loc, Center) < 28000.0f * 28000.0f)
				{
					for (int32 u = 0; u < 2; ++u)
					{
						const float UAng = Rng.FRandRange(0.0f, TWO_PI);
						const float URad = Rng.FRandRange(110.0f, 290.0f);
						FVector ULoc, UNorm;
						if (TraceGround(X + FMath::Cos(UAng) * URad, Y + FMath::Sin(UAng) * URad, ULoc, UNorm))
						{
							auto* SH = ShrubHISMs[Rng.RandRange(0, ShrubHISMs.Num() - 1)];
							PlaceCentered(SH, ULoc, FRotator(0.f, Rng.FRandRange(0.f, 360.f), 0.f), FVector(Rng.FRandRange(1.2f, 2.2f)), 10.0f);
							++TotalPlaced;
						}
					}
				}
			}
		}

		auto IsInNZTown = [](float TX, float TY) -> bool
		{
			struct FT { float X, Y, R; };
			static const FT T[] = {
				{ -845000.f,  425000.f, 120000.f }, // Queenstown CBD
				{ -285000.f,  255000.f,  95000.f }, // Frankton / Five Mile
				{  522000.f, -552000.f, 105000.f }, // Arrowtown village
				{ -620000.f,  560000.f,  75000.f }, // Kelvin Heights
				{  135000.f,  155000.f,  75000.f }, // Lake Hayes Estate
			};
			for (const FT& Z : T)
			{
				const float dX = TX - Z.X, dY = TY - Z.Y;
				if (dX * dX + dY * dY < Z.R * Z.R) return true;
			}
			return false;
		};

		// Real photogrammetry Otago schist boulders along rural hillsides & outcrops (NEVER inside towns -> ZERO boulders clipping houses!)
		const int32 BoulderAttempts = 420;
		for (int32 i = 0; i < BoulderAttempts && BoulderHISMs.Num() > 0; ++i)
		{
			const float Ang = Rng.FRandRange(0.0f, TWO_PI);
			const float Rad = FMath::Sqrt(Rng.FRand()) * 70000.0f;
			const float X = Center.X + FMath::Cos(Ang) * Rad;
			const float Y = Center.Y + FMath::Sin(Ang) * Rad;
			if (IsInNZTown(X, Y)) continue;
			if (IsNearRoad(X, Y, 1200.0f)) continue;

			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm + 50.0f) continue;

			auto* HISM = BoulderHISMs[Rng.RandRange(0, BoulderHISMs.Num() - 1)];
			const float S = Rng.FRandRange(0.9f, 2.8f);
			HISM->AddInstance(FTransform(FRotator(Rng.FRandRange(-15.f, 15.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-15.f, 15.f)), Loc - FVector(0, 0, 22.0f), FVector(S)), true);
			++TotalPlaced;
		}
	}

	// 1b. Rugged 3D Nanite Otago Schist Cliff Outcrops along BOTH Kawarau River Gorge Banks (breaks up waterline & grounds Kawarau Falls Bridge!)
	if (BoulderHISMs.Num() > 0)
	{
		for (int32 kb = 0; kb < 850; ++kb)
		{
			const float X = Rng.FRandRange(-355000.0f, -255000.0f);
			const float Y = Rng.FRandRange(388500.0f, 415000.0f);
			if (IsNearRoad(X, Y, 1150.0f)) continue;
			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm - 120.0f || Loc.Z > 32600.0f) continue;
			// Pack dark Otago schist boulders right along BOTH grassy & rocky riverbanks at the waterline (309.3m..315.5m)!
			if (Loc.Z > LakeElevCm + 500.0f && Norm.Z > 0.92f) continue;
			auto* HISM = BoulderHISMs[Rng.RandRange(0, BoulderHISMs.Num() - 1)];
			const float S = Rng.FRandRange(1.3f, 3.6f);
			HISM->AddInstance(FTransform(FRotator(Rng.FRandRange(-15.f, 15.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-15.f, 15.f)), Loc - FVector(0, 0, 32.0f), FVector(S * Rng.FRandRange(0.85f, 1.35f), S * Rng.FRandRange(0.85f, 1.35f), S * Rng.FRandRange(0.60f, 1.05f))), true);
			++TotalPlaced;
		}
	}

	// 2a. Roads agent (v55): corridor-aware roadside verge. Grass starts a varying 0.25-1.2 m beyond each road's clear
	// edge (seal edge on rural roads, back of footpath in town) and fills the band the GPU landscape grass cannot
	// resolve (landscape grass maps are one sample per landscape vertex, 9.4 m x 6.1 m here).
	if (NZRoadCorridor55::Pts.Num() > 0 && GrassHISMs.Num() > 0)
	{
		const TArray<FVector2D>& CP = NZRoadCorridor55::Pts;
		const TArray<float>& CC = NZRoadCorridor55::Clear;
		constexpr float CCell = 1500.0f;
		TMap<FIntPoint, TArray<int32>> CGrid;
		for (int32 i = 0; i < CP.Num(); ++i)
		{
			CGrid.FindOrAdd(FIntPoint(FMath::FloorToInt(CP[i].X / CCell), FMath::FloorToInt(CP[i].Y / CCell))).Add(i);
		}
		auto EdgeDist = [&](float X, float Y) -> float
		{
			float Best = 1e9f;
			const int32 CX = FMath::FloorToInt(X / CCell), CY = FMath::FloorToInt(Y / CCell);
			for (int32 DY = -1; DY <= 1; ++DY)
				for (int32 DX = -1; DX <= 1; ++DX)
					if (const TArray<int32>* B = CGrid.Find(FIntPoint(CX + DX, CY + DY)))
						for (int32 Idx : *B)
							Best = FMath::Min(Best, FVector2D::Distance(FVector2D(X, Y), CP[Idx]) - CC[Idx]);
			return Best;
		};
		for (int32 i = 0; i < CP.Num(); ++i)
		{
			const FVector2D P = CP[i];
			FVector2D Dir(1.0f, 0.0f);
			if (i > 0 && i + 1 < CP.Num() && FVector2D::Distance(CP[i - 1], P) < 700.0f && FVector2D::Distance(CP[i + 1], P) < 700.0f)
				Dir = (CP[i + 1] - CP[i - 1]).GetSafeNormal();
			else if (i + 1 < CP.Num() && FVector2D::Distance(CP[i + 1], P) < 700.0f)
				Dir = (CP[i + 1] - P).GetSafeNormal();
			const FVector2D Perp(-Dir.Y, Dir.X);
			const float EdgeN = 0.5f + 0.5f * FMath::Sin(P.X * 0.0011f + P.Y * 0.0007f) * FMath::Cos(P.Y * 0.0013f - P.X * 0.0004f);
			for (int32 g = 0; g < 16; ++g)
			{
				const float Side = Rng.FRand() < 0.5f ? -1.0f : 1.0f;
				const float Off = (g < 10) ? Rng.FRandRange(25.0f + 95.0f * EdgeN, 330.0f) : Rng.FRandRange(300.0f, 1000.0f);
				const float Along = Rng.FRandRange(-150.0f, 150.0f);
				const float X = P.X + Perp.X * Side * (CC[i] + Off) + Dir.X * Along;
				const float Y = P.Y + Perp.Y * Side * (CC[i] + Off) + Dir.Y * Along;
				if (EdgeDist(X, Y) < 25.0f + 30.0f * EdgeN) continue;
				FVector Loc, Norm;
				if (!TraceGround(X, Y, Loc, Norm)) continue;
				if (Loc.Z < LakeElevCm + 50.0f || Loc.Z > 110000.0f || Norm.Z < 0.48f) continue;
				const float TussockWave = FMath::Sin(X * 0.00018f) * FMath::Cos(Y * 0.00017f) + 0.5f * FMath::Sin((X - Y) * 0.00036f);
				const float RPick = Rng.FRand();
				int32 GIdx = 0;
				if (GrassHISMs.Num() >= 3)
				{
					if (Off < 160.0f) GIdx = (RPick < 0.78f) ? 0 : ((RPick < 0.92f) ? 2 : 1);
					else if (TussockWave > 0.34f) GIdx = (RPick < 0.52f) ? 1 : 0;
					else GIdx = (RPick < 0.86f) ? 0 : 2;
				}
				else
				{
					GIdx = Rng.RandRange(0, GrassHISMs.Num() - 1);
				}
				auto* HISM = GrassHISMs[GIdx];
				const float EdgeT = FMath::Clamp(Off / 300.0f, 0.0f, 1.0f);
				const float S = FMath::Lerp(0.62f, 1.0f, EdgeT) * ((GIdx == 0) ? Rng.FRandRange(1.05f, 1.5f) : Rng.FRandRange(0.8f, 1.15f));
				const float ZScale = S * FMath::Lerp(0.6f, 1.05f, EdgeT) * Rng.FRandRange(0.85f, 1.15f);
				PlaceCentered(HISM, Loc, FRotator(Rng.FRandRange(-5.f, 5.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-5.f, 5.f)), FVector(S, S, ZScale), 6.0f);
				++TotalPlaced;
			}
		}
	}

	// 2. Dense Continuous Roadside Meadow Carpet Ribbon (4.70m..14.5m rural/Frankton, 6.20m..14.5m urban kerb streets!)
	auto IsInUrbanKerbZone = [](float TX, float TY) -> bool
	{
		struct FT { float X, Y, R; };
		static const FT T[] = {
			{ -845000.f,  425000.f, 125000.f }, // Queenstown kerb streets
			{  522000.f, -552000.f, 110000.f }, // Arrowtown kerb streets
		};
		for (const FT& Z : T)
		{
			const float dX = TX - Z.X, dY = TY - Z.Y;
			if (dX * dX + dY * dY < Z.R * Z.R) return true;
		}
		return false;
	};
	for (int32 rIdx = 0; rIdx < RoadExclusionPointsCm.Num(); rIdx += 2)
	{
		const FVector& RP = RoadExclusionPointsCm[rIdx];
		bool bNearScenic = false;
		for (int32 cIdx = 0; cIdx < FocusCentersCm.Num(); ++cIdx)
		{
			const float MaxR = (cIdx <= 6) ? 140000.0f : 72000.0f;
			if (FVector::DistSquared2D(RP, FocusCentersCm[cIdx]) < MaxR * MaxR)
			{
				bNearScenic = true;
				break;
			}
		}
		if (!bNearScenic) continue;
		const bool bUrbanRoad = IsInUrbanKerbZone(RP.X, RP.Y);
		const float MinRoadClear = bUrbanRoad ? 620.0f : 465.0f;

		for (int32 g = 0; g < (NZRoadCorridor55::Pts.Num() > 0 ? 0 : 22) && GrassHISMs.Num() > 0; ++g)
		{
			const float Ang = Rng.FRandRange(0.0f, TWO_PI);
			const float Off = (g < 13) ? Rng.FRandRange(MinRoadClear + 15.0f, MinRoadClear + 360.0f) : Rng.FRandRange(MinRoadClear + 340.0f, 1480.0f);
			const float X = RP.X + FMath::Cos(Ang) * Off;
			const float Y = RP.Y + FMath::Sin(Ang) * Off;
			if (IsNearRoad(X, Y, MinRoadClear)) continue;

			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm + 50.0f || Loc.Z > 110000.0f || Norm.Z < 0.48f) continue;

			// Coherent 40m macro biome wave -> sweeping golden snow-tussock drifts alternating with lush continuous emerald meadow!
			const float TussockWave = FMath::Sin(X * 0.00018f) * FMath::Cos(Y * 0.00017f) + 0.5f * FMath::Sin((X - Y) * 0.00036f);
			const float RPick = Rng.FRand();
			int32 GIdx = 0;
			if (GrassHISMs.Num() >= 4)
			{
				if (Off < 680.0f)
				{
					// Immediate asphalt/curb verge: 82% lush overlapping short emerald meadow + subtle white clover!
					GIdx = (RPick < 0.82f) ? 0 : ((RPick < 0.94f) ? 2 : 1);
				}
				else if (TussockWave > 0.34f)
				{
					// Organic clustered golden snow-tussock drift (NEVER polka-dot!)
					GIdx = (RPick < 0.52f) ? 1 : 0;
				}
				else
				{
					GIdx = (RPick < 0.86f) ? 0 : 2;
				}
			}
			else if (GrassHISMs.Num() >= 3)
			{
				GIdx = (TussockWave > 0.34f && RPick < 0.45f) ? 1 : ((RPick < 0.84f) ? 0 : 2);
			}
			else
			{
				GIdx = Rng.RandRange(0, GrassHISMs.Num() - 1);
			}
			auto* HISM = GrassHISMs[GIdx];
			const float EdgeT = FMath::Clamp((Off - 405.0f) / 360.0f, 0.0f, 1.0f);
			// Broad overlapping meadow tufts right up to asphalt & curbs -> ZERO bare blurry olive ground!
			const float S = (GIdx == 0) ? Rng.FRandRange(1.05f, 1.55f) : Rng.FRandRange(0.78f, 1.15f);
			const float ZScale = S * FMath::Lerp(0.68f, 1.05f, EdgeT) * Rng.FRandRange(0.88f, 1.12f);
			PlaceCentered(HISM, Loc, FRotator(Rng.FRandRange(-5.f, 5.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-5.f, 5.f)),
				FVector(S, S, ZScale), 6.0f);
			++TotalPlaced;
		}

		for (int32 s = 0; s < 1 && ShrubHISMs.Num() > 0; ++s)
		{
			const float Ang = Rng.FRandRange(0.0f, TWO_PI);
			const float Off = Rng.FRandRange(1400.0f, 4200.0f);
			const float X = RP.X + FMath::Cos(Ang) * Off;
			const float Y = RP.Y + FMath::Sin(Ang) * Off;
			if (IsNearRoad(X, Y, 1380.0f)) continue;

			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm + 300.0f || Loc.Z > 108000.0f || Norm.Z < 0.56f) continue;

			auto* HISM = ShrubHISMs[Rng.RandRange(0, ShrubHISMs.Num() - 1)];
			const float S = Rng.FRandRange(1.0f, 1.8f);
			PlaceCentered(HISM, Loc, FRotator(Rng.FRandRange(-5.f, 5.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-5.f, 5.f)), FVector(S), 8.0f);
			++TotalPlaced;
		}
	}

	// 3. Legacy horizontal-card conifers RETIRED -> 100% 3D Nanite Voxel Quixel Megaplants handle all forests!
	for (int32 g = 0; g < 0 && TreeHISMs.Num() > 0; ++g)
	{
		const float GX = Rng.FRandRange(-940000.0f, 820000.0f);
		const float GY = Rng.FRandRange(-580000.0f, 580000.0f);
		const int32 GroveSize = Rng.RandRange(6, 12);
		for (int32 t = 0; t < GroveSize; ++t)
		{
			const float TAng = Rng.FRandRange(0.0f, TWO_PI);
			const float TRad = FMath::Sqrt(Rng.FRand()) * 9500.0f; // 95m organic alpine conifer forest cluster
			const float X = GX + FMath::Cos(TAng) * TRad;
			const float Y = GY + FMath::Sin(TAng) * TRad;
			if (IsNearRoad(X, Y, 2100.0f)) continue;

			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm + 160.0f || Loc.Z > 94000.0f || Norm.Z < 0.56f) continue;

			auto* HISM = TreeHISMs[Rng.RandRange(0, TreeHISMs.Num() - 1)];
			const float S = Rng.FRandRange(0.95f, 1.75f);
			const FVector ScaleVec(S * Rng.FRandRange(0.88f, 1.16f), S * Rng.FRandRange(0.88f, 1.16f), S * Rng.FRandRange(0.92f, 1.24f));
			HISM->AddInstance(FTransform(FRotator(Rng.FRandRange(-2.f, 2.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-2.f, 2.f)), Loc - FVector(0, 0, 24.0f), ScaleVec), true);
			++TotalPlaced;
		}
	}

	// 3b/3c/3d Legacy horizontal-card conifers COMPLETELY RETIRED -> 100% 3D Nanite Voxel Quixel Megaplants handle ALL forests!
	for (int32 g = 0; g < 0 && TreeHISMs.Num() > 0; ++g)
	{
		const float GX = Rng.FRandRange(-480000.0f, 340000.0f);
		const float GY = Rng.FRandRange(240000.0f, 600000.0f);
		const int32 GroveSize = Rng.RandRange(14, 24);
		for (int32 t = 0; t < GroveSize; ++t)
		{
			const float TAng = Rng.FRandRange(0.0f, TWO_PI);
			const float TRad = FMath::Sqrt(Rng.FRand()) * 9000.0f;
			const float X = GX + FMath::Cos(TAng) * TRad;
			const float Y = GY + FMath::Sin(TAng) * TRad;
			if (IsNearRoad(X, Y, 2600.0f)) continue;

			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm + 120.0f || Loc.Z > 88000.0f || Norm.Z < 0.56f) continue;

			auto* HISM = TreeHISMs[Rng.RandRange(0, TreeHISMs.Num() - 1)];
			const float S = Rng.FRandRange(1.10f, 2.05f);
			const FVector ScaleVec(S * Rng.FRandRange(0.90f, 1.18f), S * Rng.FRandRange(0.90f, 1.18f), S * Rng.FRandRange(0.95f, 1.26f));
			HISM->AddInstance(FTransform(FRotator(Rng.FRandRange(-2.f, 2.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-2.f, 2.f)), Loc - FVector(0, 0, 26.0f), ScaleVec), true);
			++TotalPlaced;
		}
	}

	// 3c. Legacy Crown Range conifers retired (handled by PopulateMegaplantsBiome)
	for (int32 g = 0; g < 0 && TreeHISMs.Num() > 0; ++g)
	{
		const float GX = Rng.FRandRange(120000.0f, 780000.0f);
		const float GY = Rng.FRandRange(-320000.0f, 280000.0f);
		const int32 GroveSize = Rng.RandRange(12, 20);
		for (int32 t = 0; t < GroveSize; ++t)
		{
			const float TAng = Rng.FRandRange(0.0f, TWO_PI);
			const float TRad = FMath::Sqrt(Rng.FRand()) * 7800.0f;
			const float X = GX + FMath::Cos(TAng) * TRad;
			const float Y = GY + FMath::Sin(TAng) * TRad;
			if (IsNearRoad(X, Y, 2400.0f)) continue;

			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm + 200.0f || Loc.Z > 92000.0f || Norm.Z < 0.56f) continue;

			auto* HISM = TreeHISMs[Rng.RandRange(0, TreeHISMs.Num() - 1)];
			const float S = Rng.FRandRange(0.95f, 1.85f);
			const FVector ScaleVec(S * Rng.FRandRange(0.88f, 1.16f), S * Rng.FRandRange(0.88f, 1.16f), S * Rng.FRandRange(0.92f, 1.25f));
			HISM->AddInstance(FTransform(FRotator(Rng.FRandRange(-2.f, 2.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-2.f, 2.f)), Loc - FVector(0, 0, 26.0f), ScaleVec), true);
			++TotalPlaced;
		}
	}

	// 3d. Legacy Queenstown Hill conifers retired (handled by PopulateMegaplantsBiome)
	for (int32 g = 0; g < 0 && TreeHISMs.Num() > 0; ++g)
	{
		const float GX = Rng.FRandRange(-945000.0f, -540000.0f);
		const float GY = Rng.FRandRange(180000.0f, 540000.0f);
		const int32 GroveSize = Rng.RandRange(14, 24);
		for (int32 t = 0; t < GroveSize; ++t)
		{
			const float TAng = Rng.FRandRange(0.0f, TWO_PI);
			const float TRad = FMath::Sqrt(Rng.FRand()) * 8500.0f;
			const float X = GX + FMath::Cos(TAng) * TRad;
			const float Y = GY + FMath::Sin(TAng) * TRad;
			if (IsNearRoad(X, Y, 2200.0f)) continue;

			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm + 140.0f || Loc.Z > 94000.0f || Norm.Z < 0.44f) continue;

			auto* HISM = TreeHISMs[Rng.RandRange(0, TreeHISMs.Num() - 1)];
			const float S = Rng.FRandRange(1.00f, 1.95f);
			const FVector ScaleVec(S * Rng.FRandRange(0.88f, 1.16f), S * Rng.FRandRange(0.88f, 1.16f), S * Rng.FRandRange(0.94f, 1.28f));
			HISM->AddInstance(FTransform(FRotator(Rng.FRandRange(-2.f, 2.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-2.f, 2.f)), Loc - FVector(0, 0, 28.0f), ScaleVec), true);
			++TotalPlaced;
		}
	}

	// 4. Rugged Lake Wakatipu Shoreline Rock & Boulder Belt right along the wet shingle waterline!
	for (int32 i = 0; i < 1800 && BoulderHISMs.Num() > 0; ++i)
	{
		const float X = Rng.FRandRange(-820000.0f, 120000.0f);
		const float Y = Rng.FRandRange(-220000.0f, 520000.0f);
		if (IsNearRoad(X, Y, 850.0f)) continue;
		FVector Loc, Norm;
		if (!TraceGround(X, Y, Loc, Norm)) continue;
		if (Loc.Z < LakeElevCm - 35.0f || Loc.Z > LakeElevCm + 280.0f) continue;
		auto* HISM = BoulderHISMs[Rng.RandRange(0, BoulderHISMs.Num() - 1)];
		const float S = Rng.FRandRange(1.0f, 3.2f);
		HISM->AddInstance(FTransform(FRotator(Rng.FRandRange(-12.f, 12.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-12.f, 12.f)), Loc - FVector(0, 0, 26.0f), FVector(S)), true);
		++TotalPlaced;
	}

	UE_LOG(LogTemp, Log, TEXT("[NZLandscapeBuilder] Populated Alpine Biome with %d photogrammetry HISM instances!"), TotalPlaced);
	return TotalPlaced;
#else
	return 0;
#endif
}

int32 UNZLandscapeBuilder::SpawnUrbanBuildingsHISM(
	UObject* WorldContextObject,
	UStaticMesh* PrefabMesh,
	const FString& GroupLabel,
	const TArray<FTransform>& Transforms,
	float MaxDrawDistanceCm)
{
#if WITH_EDITOR
	if (!WorldContextObject || !PrefabMesh || Transforms.Num() == 0) return 0;
	UWorld* World = WorldContextObject->GetWorld();
	if (!World) return 0;

	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	AActor* Host = World->SpawnActor<AActor>(AActor::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, SP);
	if (!Host) return 0;
	Host->SetActorLabel(GroupLabel);

	USceneComponent* Root = NewObject<USceneComponent>(Host, TEXT("UrbanRoot"));
	Root->SetMobility(EComponentMobility::Static);
	Host->SetRootComponent(Root);
	Host->AddInstanceComponent(Root);
	Root->RegisterComponent();

	UHierarchicalInstancedStaticMeshComponent* HISM = NewObject<UHierarchicalInstancedStaticMeshComponent>(Host, *GroupLabel);
	HISM->SetMobility(EComponentMobility::Static);
	HISM->SetStaticMesh(PrefabMesh);
	HISM->SetCastShadow(true);
	if (GroupLabel.Contains(TEXT("StreetLamp")) || GroupLabel.Contains(TEXT("Chevron")))
	{
		// Keep thin QLDC streetlight poles casting crisp directional shadows onto highways & roundabouts!
		HISM->SetBoundsScale(2.4f);
	}
	HISM->bCastContactShadow = false;
	HISM->bAffectDistanceFieldLighting = false;
	HISM->SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);
	HISM->SetCollisionProfileName(TEXT("BlockAll"));
	HISM->SetCullDistances(0, FMath::RoundToInt(MaxDrawDistanceCm));
	HISM->AttachToComponent(Root, FAttachmentTransformRules::KeepRelativeTransform);
	Host->AddInstanceComponent(HISM);
	HISM->RegisterComponent();

	HISM->AddInstances(Transforms, false, true);
	UE_LOG(LogTemp, Log, TEXT("[NZLandscapeBuilder] Spawned HISM '%s' with %d true 3D NZ building instances!"), *GroupLabel, Transforms.Num());
	return Transforms.Num();
#else
	return 0;
#endif
}

int32 UNZLandscapeBuilder::SpawnPropsHISM(
	UObject* WorldContextObject,
	UStaticMesh* Mesh,
	int32 OverrideMatSlot,
	UMaterialInterface* OverrideMat,
	const FString& GroupLabel,
	const TArray<FTransform>& Transforms,
	float MaxDrawDistanceCm,
	bool bCastShadow,
	bool bEnableCollision)
{
#if WITH_EDITOR
	if (!WorldContextObject || !Mesh || Transforms.Num() == 0) return 0;
	UWorld* World = WorldContextObject->GetWorld();
	if (!World) return 0;

	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	AActor* Host = World->SpawnActor<AActor>(AActor::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, SP);
	if (!Host) return 0;
	Host->SetActorLabel(GroupLabel);

	USceneComponent* Root = NewObject<USceneComponent>(Host, TEXT("PropRoot"));
	Root->SetMobility(EComponentMobility::Static);
	Host->SetRootComponent(Root);
	Host->AddInstanceComponent(Root);
	Root->RegisterComponent();

	UHierarchicalInstancedStaticMeshComponent* HISM = NewObject<UHierarchicalInstancedStaticMeshComponent>(Host, *GroupLabel);
	HISM->SetMobility(EComponentMobility::Static);
	HISM->SetStaticMesh(Mesh);
	if (OverrideMat && OverrideMatSlot >= 0)
	{
		HISM->SetMaterial(OverrideMatSlot, OverrideMat);
	}
	HISM->SetCastShadow(bCastShadow);
	HISM->bCastContactShadow = false;
	HISM->bAffectDistanceFieldLighting = false;
	if (bEnableCollision)
	{
		HISM->SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);
		HISM->SetCollisionProfileName(TEXT("BlockAll"));
	}
	else
	{
		HISM->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	}
	HISM->SetCullDistances(static_cast<int32>(MaxDrawDistanceCm * 0.8f), FMath::RoundToInt(MaxDrawDistanceCm));
	HISM->AttachToComponent(Root, FAttachmentTransformRules::KeepRelativeTransform);
	Host->AddInstanceComponent(HISM);
	HISM->RegisterComponent();

	HISM->AddInstances(Transforms, false, true);
	return Transforms.Num();
#else
	return 0;
#endif
}

int32 UNZLandscapeBuilder::PopulateMegaplantsBiome(
	UObject* WorldContextObject,
	const TArray<FVector>& FocusCentersCm,
	const TArray<FVector>& RoadExclusionPointsCm,
	float LakeElevCm,
	const TArray<USkeletalMesh*>& ConiferMeshes,
	const TArray<USkeletalMesh*>& PoplarMeshes,
	const TArray<USkeletalMesh*>& DeciduousMeshes,
	const TArray<USkeletalMesh*>& UnderstoryMeshes)
{
#if WITH_EDITOR
	if (!WorldContextObject) return 0;
	UWorld* World = WorldContextObject->GetWorld();
	if (!World) return 0;

	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	AActor* Host = World->SpawnActor<AActor>(AActor::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, SP);
	if (!Host) return 0;
	Host->SetActorLabel(TEXT("NZ_QuixelMegaplants_Biome"));

	USceneComponent* Root = NewObject<USceneComponent>(Host, TEXT("MegaplantsRoot"));
	Root->SetMobility(EComponentMobility::Static);
	Host->SetRootComponent(Root);
	Host->AddInstanceComponent(Root);
	Root->RegisterComponent();

	// Spatial hash for fast road + urban building pad exclusion (50m cells)
	constexpr float CellSize = 5000.0f;
	TMap<FIntPoint, TArray<FVector2D>> ExclGrid;
	ExclGrid.Reserve(RoadExclusionPointsCm.Num() / 2 + 128);
	for (const FVector& P : RoadExclusionPointsCm)
	{
		const FIntPoint Key(FMath::FloorToInt(P.X / CellSize), FMath::FloorToInt(P.Y / CellSize));
		ExclGrid.FindOrAdd(Key).Add(FVector2D(P.X, P.Y));
	}

	auto IsNearExcluded = [&](float X, float Y, float MinDistCm) -> bool
	{
		const float MinSq = MinDistCm * MinDistCm;
		const int32 CX = FMath::FloorToInt(X / CellSize);
		const int32 CY = FMath::FloorToInt(Y / CellSize);
		const int32 RadCells = FMath::CeilToInt(MinDistCm / CellSize);
		for (int32 dx = -RadCells; dx <= RadCells; ++dx)
		{
			for (int32 dy = -RadCells; dy <= RadCells; ++dy)
			{
				if (const TArray<FVector2D>* Bucket = ExclGrid.Find(FIntPoint(CX + dx, CY + dy)))
				{
					for (const FVector2D& Q : *Bucket)
					{
						if (FVector2D::DistSquared(FVector2D(X, Y), Q) < MinSq)
						{
							return true;
						}
					}
				}
			}
		}
		return false;
	};

	auto TraceGround = [&](float X, float Y, FVector& OutLoc, FVector& OutNorm) -> bool
	{
		FHitResult Hit;
		FCollisionQueryParams QP(SCENE_QUERY_STAT(NZMegaplantsTrace), false);
		if (World->LineTraceSingleByChannel(Hit, FVector(X, Y, 250000.0f), FVector(X, Y, -50000.0f), ECC_WorldStatic, QP))
		{
			if (Hit.GetActor() && Hit.GetActor()->IsA<ALandscapeProxy>())
			{
				OutLoc = Hit.ImpactPoint;
				OutNorm = Hit.ImpactNormal;
				return true;
			}
		}
		return false;
	};

	auto MakeISMC = [&](const TArray<USkeletalMesh*>& Meshes, const TCHAR* Prefix, int32 MaxDrawDistCm, bool bCastShadow) -> TArray<UInstancedSkinnedMeshComponent*>
	{
		TArray<UInstancedSkinnedMeshComponent*> Out;
		for (int32 i = 0; i < Meshes.Num(); ++i)
		{
			USkeletalMesh* SM = Meshes[i];
			if (!SM) continue;
			const FName CompName(*FString::Printf(TEXT("%s_%d"), Prefix, i));
			UInstancedSkinnedMeshComponent* Comp = NewObject<UInstancedSkinnedMeshComponent>(Host, CompName);
			Comp->SetMobility(EComponentMobility::Static);
			Comp->SetSkinnedAsset(SM);
			Comp->SetCastShadow(bCastShadow);
			Comp->bCastContactShadow = false;
			Comp->bAffectDistanceFieldLighting = false;
			Comp->SetCollisionEnabled(ECollisionEnabled::NoCollision);
			Comp->SetCullDistances(0, MaxDrawDistCm);
			Comp->AttachToComponent(Root, FAttachmentTransformRules::KeepRelativeTransform);
			Host->AddInstanceComponent(Comp);
			Comp->RegisterComponent();
			Out.Add(Comp);
		}
		return Out;
	};

	TArray<UInstancedSkinnedMeshComponent*> Conifers   = MakeISMC(ConiferMeshes,   TEXT("MP_Conifer"),   520000, true);
	TArray<UInstancedSkinnedMeshComponent*> Poplars    = MakeISMC(PoplarMeshes,    TEXT("MP_Poplar"),    380000, true);
	TArray<UInstancedSkinnedMeshComponent*> Deciduous  = MakeISMC(DeciduousMeshes, TEXT("MP_Deciduous"), 260000, true);
	TArray<UInstancedSkinnedMeshComponent*> Understory = MakeISMC(UnderstoryMeshes, TEXT("MP_Understory"), 42000, false);

	FRandomStream Rng(458009);
	int32 TotalPlaced = 0;

	// Tree-to-tree spatial spacing hash (6.0m minimum spacing -> ZERO two trees ever clipping through each other!)
	constexpr float TreeCellCm = 650.0f;
	TMap<FIntPoint, TArray<FVector2D>> TreeGrid;
	auto TryReserveTreeSpot = [&](float X, float Y, float MinSpacingCm) -> bool
	{
		const float MinSq = MinSpacingCm * MinSpacingCm;
		const int32 CX = FMath::FloorToInt(X / TreeCellCm);
		const int32 CY = FMath::FloorToInt(Y / TreeCellCm);
		for (int32 dx = -1; dx <= 1; ++dx)
		{
			for (int32 dy = -1; dy <= 1; ++dy)
			{
				if (const TArray<FVector2D>* B = TreeGrid.Find(FIntPoint(CX + dx, CY + dy)))
				{
					for (const FVector2D& Q : *B)
					{
						if (FVector2D::DistSquared(FVector2D(X, Y), Q) < MinSq) return false;
					}
				}
			}
		}
		TreeGrid.FindOrAdd(FIntPoint(CX, CY)).Add(FVector2D(X, Y));
		return true;
	};

	// 1. Hero Scenic & Urban Focus Centers: 100% 3D Nanite Voxel Quixel Megaplants (replaces ALL coarse alpha-card trees!)
	for (int32 cIdx = 0; cIdx < FocusCentersCm.Num(); ++cIdx)
	{
		const FVector& Center = FocusCentersCm[cIdx];
		const bool bHero = (cIdx <= 3);
		const bool bUrban = (cIdx >= FocusCentersCm.Num() - 4);
		const int32 NumGroves = bHero ? 135 : (bUrban ? 85 : 65);

		for (int32 g = 0; g < NumGroves; ++g)
		{
			const float GAng = Rng.FRandRange(0.0f, TWO_PI);
			const float GRad = FMath::Sqrt(Rng.FRand()) * (bUrban ? 65000.0f : 95000.0f);
			const float GX = Center.X + FMath::Cos(GAng) * GRad;
			const float GY = Center.Y + FMath::Sin(GAng) * GRad;

			// Pick grove species theme organically: 52% conifer, 30% birch/rowan, 18% columnar Lombardy poplar windbreak!
			const float SpeciesPick = Rng.FRand();
			const bool bPoplarGrove = (SpeciesPick > 0.82f && Poplars.Num() > 0);
			const bool bDecidGrove  = (!bPoplarGrove && SpeciesPick > 0.52f && Deciduous.Num() > 0);

			const int32 CountInGrove = bPoplarGrove ? Rng.RandRange(4, 8) : Rng.RandRange(4, 9);
			const float RowYaw = Rng.FRandRange(0.0f, TWO_PI);

			for (int32 t = 0; t < CountInGrove; ++t)
			{
				float X = GX;
				float Y = GY;
				if (bPoplarGrove)
				{
					// Iconic Otago/Arrowtown windbreak line of Lombardy poplars!
					const float Step = (t - CountInGrove * 0.5f) * Rng.FRandRange(550.0f, 820.0f);
					X = GX + FMath::Cos(RowYaw) * Step + Rng.FRandRange(-180.0f, 180.0f);
					Y = GY + FMath::Sin(RowYaw) * Step + Rng.FRandRange(-180.0f, 180.0f);
				}
				else
				{
					const float TAng = Rng.FRandRange(0.0f, TWO_PI);
					const float TRad = FMath::Sqrt(Rng.FRand()) * 3600.0f;
					X = GX + FMath::Cos(TAng) * TRad;
					Y = GY + FMath::Sin(TAng) * TRad;
				}
				if (IsNearExcluded(X, Y, 2450.0f)) continue;
				if (!TryReserveTreeSpot(X, Y, 620.0f)) continue;

				FVector Loc, Norm;
				if (!TraceGround(X, Y, Loc, Norm)) continue;
				if (Loc.Z < LakeElevCm + 160.0f || Loc.Z > 94000.0f || Norm.Z < 0.54f) continue;

				UInstancedSkinnedMeshComponent* Comp = nullptr;
				float S = 1.0f;
				if (bPoplarGrove && Poplars.Num() > 0)
				{
					Comp = Poplars[Rng.RandRange(0, Poplars.Num() - 1)];
					S = Rng.FRandRange(0.72f, 1.04f);
				}
				else if (bDecidGrove && Deciduous.Num() > 0)
				{
					Comp = Deciduous[Rng.RandRange(0, Deciduous.Num() - 1)];
					S = Rng.FRandRange(0.85f, 1.24f);
				}
				else if (Conifers.Num() > 0)
				{
					Comp = Conifers[Rng.RandRange(0, Conifers.Num() - 1)];
					S = Rng.FRandRange(0.78f, 1.18f);
				}
				if (!Comp) continue;

				const FVector ScaleVec(S * Rng.FRandRange(0.90f, 1.12f), S * Rng.FRandRange(0.90f, 1.12f), S * Rng.FRandRange(0.92f, 1.16f));
				Comp->AddInstance(
					FTransform(FRotator(Rng.FRandRange(-2.5f, 2.5f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-2.5f, 2.5f)), Loc - FVector(0, 0, 22.0f), ScaleVec),
					INDEX_NONE,
					true);
				++TotalPlaced;
			}
		}
	}

	// 2. Clustered 100% 3D Nanite Voxel Megaplants Forest Belts (Queenstown Hill, Arrowtown, Lake Hayes, Frankton, Kawarau Gorge South-Bank!)
	const FVector ValleyCenters[7] = {
		FVector( 504632.0f, -570674.0f, 41459.0f), // 0: Arrowtown & Tobins Track hillside
		FVector( 335000.0f, -185000.0f, 34000.0f), // 1: Lake Hayes
		FVector(-340000.0f,  310000.0f, 34500.0f), // 2: Frankton Arm shoreline & Kelvin Peninsula
		FVector(-300820.0f,  405000.0f, 34000.0f), // 3: Kawarau Bridge / Gorge flanks
		FVector(-835000.0f,  425000.0f, 36000.0f), // 4: Queenstown Hill & Ben Lomond conifer backdrop!
		FVector( 560000.0f, -120000.0f, 42000.0f), // 5: McDonnell / Crown Range Valley slopes!
		FVector(-301000.0f,  425000.0f, 36500.0f), // 6: Kawarau Gorge South-Bank Forest Wall directly facing Kawarau Falls Bridge!
	};
	for (int32 vc = 0; vc < 7; ++vc)
	{
		const bool bArrowtown = (vc == 0);
		const bool bKawarau = (vc == 3 || vc == 6);
		const bool bQTownHill = (vc == 4);
		const int32 GroveCount = (vc == 6) ? 190 : (bKawarau ? 140 : (bQTownHill ? 185 : (bArrowtown ? 165 : 95)));
		for (int32 g = 0; g < GroveCount; ++g)
		{
			const float Ang = Rng.FRandRange(0.0f, TWO_PI);
			const float Rad = FMath::Sqrt(Rng.FRand()) * ((vc == 6) ? 48000.0f : (bKawarau ? 82000.0f : 115000.0f));
			const float GX = ValleyCenters[vc].X + FMath::Cos(Ang) * Rad;
			const float GY = ValleyCenters[vc].Y + FMath::Sin(Ang) * Rad;
			// Tightly clustered real alpine forest stands (8..16 trees per stand, natural open clearings between stands!)
			const bool bUseConifer = ((bKawarau || bQTownHill) ? (Rng.FRand() < 0.78f) : (bArrowtown ? (Rng.FRand() < 0.38f) : (Rng.FRand() < 0.60f))) && Conifers.Num() > 0;
			const int32 N = Rng.RandRange(8, 16);
			for (int32 t = 0; t < N; ++t)
			{
				const float TAng = Rng.FRandRange(0.0f, TWO_PI);
				const float TRad = FMath::Sqrt(Rng.FRand()) * 3200.0f;
				const float X = GX + FMath::Cos(TAng) * TRad;
				const float Y = GY + FMath::Sin(TAng) * TRad;
				// Urban avenues in Arrowtown & Queenstown allow lush street trees 11m off centerline; Kawarau Bridge keeps 24.5m span clearance!
				const float MinClr = bKawarau ? 2450.0f : ((bArrowtown || bQTownHill) ? 1150.0f : 2050.0f);
				if (IsNearExcluded(X, Y, MinClr)) continue;
				if (!TryReserveTreeSpot(X, Y, 520.0f)) continue;
				FVector Loc, Norm;
				if (!TraceGround(X, Y, Loc, Norm)) continue;
				if (Loc.Z < LakeElevCm + 180.0f || Loc.Z > 92000.0f || Norm.Z < ((bKawarau || bArrowtown) ? 0.34f : 0.52f)) continue;

				auto* Comp = bUseConifer ? Conifers[Rng.RandRange(0, Conifers.Num() - 1)]
					: (Deciduous.Num() > 0 ? Deciduous[Rng.RandRange(0, Deciduous.Num() - 1)] : (Conifers.Num() > 0 ? Conifers[0] : nullptr));
				if (!Comp) continue;
				const float S = bUseConifer ? Rng.FRandRange(0.82f, 1.32f) : Rng.FRandRange(0.95f, 1.44f);
				Comp->AddInstance(FTransform(FRotator(Rng.FRandRange(-2.f, 2.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-2.f, 2.f)), Loc - FVector(0, 0, 24.0f), FVector(S)), INDEX_NONE, true);
				++TotalPlaced;
				// Root forest trees with authentic native NZ Bracken Fern & Heather understory around trunks!
				if (Understory.Num() > 0 && (t % 2 == 0))
				{
					const float UAng = Rng.FRandRange(0.0f, TWO_PI);
					const float URad = Rng.FRandRange(130.0f, 320.0f);
					FVector ULoc, UNorm;
					if (TraceGround(X + FMath::Cos(UAng) * URad, Y + FMath::Sin(UAng) * URad, ULoc, UNorm))
					{
						auto* UComp = Understory[Rng.RandRange(0, Understory.Num() - 1)];
						const float US = Rng.FRandRange(1.4f, 2.4f);
						UComp->AddInstance(FTransform(FRotator(0.f, Rng.FRandRange(0.f, 360.f), 0.f), ULoc - FVector(0, 0, 6.0f), FVector(US)), INDEX_NONE, true);
						++TotalPlaced;
					}
				}
			}
		}
	}

	// 3. Native NZ Bracken Fern & Sub-Alpine Purple Heather along scenic roadside verges!
	for (int32 rIdx = 0; rIdx < RoadExclusionPointsCm.Num() && Understory.Num() > 0; rIdx += 5)
	{
		const FVector& RP = RoadExclusionPointsCm[rIdx];
		bool bNearScenic = false;
		for (int32 cIdx = 0; cIdx < FocusCentersCm.Num(); ++cIdx)
		{
			const float MaxR = (cIdx <= 3) ? 140000.0f : 65000.0f;
			if (FVector::DistSquared2D(RP, FocusCentersCm[cIdx]) < MaxR * MaxR)
			{
				bNearScenic = true;
				break;
			}
		}
		if (!bNearScenic) continue;

		for (int32 u = 0; u < 3; ++u)
		{
			const float Ang = Rng.FRandRange(0.0f, TWO_PI);
			const float Off = Rng.FRandRange(680.0f, 2200.0f);
			const float X = RP.X + FMath::Cos(Ang) * Off;
			const float Y = RP.Y + FMath::Sin(Ang) * Off;
			if (IsNearExcluded(X, Y, 640.0f)) continue;

			FVector Loc, Norm;
			if (!TraceGround(X, Y, Loc, Norm)) continue;
			if (Loc.Z < LakeElevCm + 90.0f || Loc.Z > 105000.0f || Norm.Z < 0.52f) continue;

			auto* Comp = Understory[Rng.RandRange(0, Understory.Num() - 1)];
			const float S = Rng.FRandRange(1.35f, 2.35f);
			Comp->AddInstance(FTransform(FRotator(Rng.FRandRange(-6.f, 6.f), Rng.FRandRange(0.f, 360.f), Rng.FRandRange(-6.f, 6.f)), Loc - FVector(0, 0, 6.0f), FVector(S)), INDEX_NONE, true);
			++TotalPlaced;
		}
	}

	UE_LOG(LogTemp, Log, TEXT("[NZLandscapeBuilder] Populated Quixel Megaplants Biome with %d GPU-instanced Nanite Skinned Foliage instances!"), TotalPlaced);
	return TotalPlaced;
#else
	return 0;
#endif
}

int32 UNZLandscapeBuilder::SpawnTownLotDressing(
	UObject* WorldContextObject,
	const TArray<FVector>& BuildingLocationsCm,
	const TArray<float>& BuildingYawsDeg,
	const TArray<FVector>& RoadCenterPointsCm,
	UStaticMesh* DrivewayMesh,
	UMaterialInterface* DrivewayMat,
	UStaticMesh* FenceMesh,
	const TArray<UStaticMesh*>& HedgeMeshes,
	const TArray<UStaticMesh*>& UrbanPropMeshes,
	UStaticMesh* PlinthMesh,
	UStaticMesh* ParkedBodyMesh,
	UStaticMesh* ParkedWheelMesh)
{
#if WITH_EDITOR
	if (!WorldContextObject || BuildingLocationsCm.Num() == 0) return 0;
	UWorld* World = WorldContextObject->GetWorld();
	if (!World) return 0;

	// Build spatial hash of road centerlines (cell = 15m) for fast road-clearance & street-orientation lookup!
	constexpr float CellCm = 1500.0f;
	TMap<FIntPoint, TArray<FVector2D>> RoadGrid;
	for (const FVector& RP : RoadCenterPointsCm)
	{
		RoadGrid.FindOrAdd(FIntPoint(FMath::FloorToInt(RP.X / CellCm), FMath::FloorToInt(RP.Y / CellCm))).Add(FVector2D(RP.X, RP.Y));
	}

	auto FindNearestRoad = [&](float X, float Y, FVector2D& OutRoadPt, float& OutDistCm) -> bool
	{
		const int32 CX = FMath::FloorToInt(X / CellCm);
		const int32 CY = FMath::FloorToInt(Y / CellCm);
		float BestSq = 6500.0f * 6500.0f;
		bool bFound = false;
		for (int32 DY = -4; DY <= 4; ++DY)
		{
			for (int32 DX = -4; DX <= 4; ++DX)
			{
				if (const TArray<FVector2D>* B = RoadGrid.Find(FIntPoint(CX + DX, CY + DY)))
				{
					for (const FVector2D& P : *B)
					{
						const float D2 = FVector2D::DistSquared(FVector2D(X, Y), P);
						if (D2 < BestSq)
						{
							BestSq = D2;
							OutRoadPt = P;
							bFound = true;
						}
					}
				}
			}
		}
		OutDistCm = FMath::Sqrt(BestSq);
		return bFound;
	};

	auto IsNearAnyRoad = [&](float X, float Y, float MinCm) -> bool
	{
		FVector2D Dummy;
		float D = 0.0f;
		return FindNearestRoad(X, Y, Dummy, D) && (D < MinCm);
	};

	FCollisionQueryParams TraceParams(FName(TEXT("TownLotTrace")), false);
	auto TraceTerrain = [&](float X, float Y, FVector& OutLoc, FVector& OutNorm) -> bool
	{
		TArray<FHitResult> Hits;
		if (World->LineTraceMultiByChannel(Hits, FVector(X, Y, 260000.0f), FVector(X, Y, 15000.0f), ECC_WorldStatic, TraceParams))
		{
			for (const FHitResult& H : Hits)
			{
				if (H.GetActor() && H.GetActor()->IsA<ALandscape>())
				{
					OutLoc = H.ImpactPoint;
					OutNorm = H.ImpactNormal;
					return true;
				}
			}
		}
		return false;
	};

	AActor* LotActor = World->SpawnActor<AActor>(AActor::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator);
	LotActor->SetActorLabel(TEXT("NZ_TownLotDressing_HISM"));
	USceneComponent* Root = NewObject<USceneComponent>(LotActor, TEXT("TownLotRoot"));
	Root->CreationMethod = EComponentCreationMethod::Instance;
	Root->SetMobility(EComponentMobility::Static);
	LotActor->SetRootComponent(Root);
	LotActor->AddInstanceComponent(Root);
	Root->RegisterComponent();

	auto MakeHISM = [&](UStaticMesh* Mesh, const FString& Name, bool bShadow, int32 EndCull, UMaterialInterface* Mat0 = nullptr) -> UHierarchicalInstancedStaticMeshComponent*
	{
		if (!Mesh) return nullptr;
		auto* H = NewObject<UHierarchicalInstancedStaticMeshComponent>(LotActor, *Name);
		H->CreationMethod = EComponentCreationMethod::Instance;
		H->SetMobility(EComponentMobility::Static);
		H->SetStaticMesh(Mesh);
		if (Mat0) H->SetMaterial(0, Mat0);
		H->SetCastShadow(bShadow);
		H->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		H->InstanceStartCullDistance = static_cast<int32>(EndCull * 0.72f);
		H->InstanceEndCullDistance = EndCull;
		H->AttachToComponent(Root, FAttachmentTransformRules::KeepRelativeTransform);
		LotActor->AddInstanceComponent(H);
		H->RegisterComponent();
		return H;
	};

	auto* DriveHISM = MakeHISM(DrivewayMesh, TEXT("TownDrivewaysHISM"), false, 65000, DrivewayMat);
	auto* FenceHISM = MakeHISM(FenceMesh, TEXT("TownLotFencesHISM"), true, 52000);
	auto* PlinthHISM = MakeHISM(PlinthMesh, TEXT("TownHillsidePlinthsHISM"), true, 85000, DrivewayMat);
	auto* CarBodyHISM = MakeHISM(ParkedBodyMesh, TEXT("TownParkedCarBodyHISM"), true, 75000);
	auto* CarWheelHISM = MakeHISM(ParkedWheelMesh, TEXT("TownParkedCarWheelHISM"), true, 75000);
	TArray<UHierarchicalInstancedStaticMeshComponent*> HedgeHISMs, PropHISMs;
	for (int32 i = 0; i < HedgeMeshes.Num(); ++i)
		if (auto* C = MakeHISM(HedgeMeshes[i], FString::Printf(TEXT("TownHedgeHISM_%d"), i), true, 48000)) HedgeHISMs.Add(C);
	for (int32 i = 0; i < UrbanPropMeshes.Num(); ++i)
		if (auto* C = MakeHISM(UrbanPropMeshes[i], FString::Printf(TEXT("TownPropHISM_%d"), i), true, 65000)) PropHISMs.Add(C);

	// Exact wheel hub offsets for sleek modern road coupe SM_SportsCar + SM_SportsCar_Wheel (NO dune buggies!)
	static const FVector CoupeWheelOffsets[4] = {
		FVector( 146.0f, -84.0f, 36.0f),
		FVector( 146.0f,  84.0f, 36.0f),
		FVector(-136.0f, -84.0f, 36.0f),
		FVector(-136.0f,  84.0f, 36.0f),
	};

	FRandomStream Rng(470053);
	int32 Total = 0;
	const int32 NumB = FMath::Min(BuildingLocationsCm.Num(), BuildingYawsDeg.Num());

	for (int32 i = 0; i < NumB; ++i)
	{
		const FVector BLoc = BuildingLocationsCm[i];
		FVector2D NearRoad;
		float DistToRoad = 0.0f;
		if (!FindNearestRoad(BLoc.X, BLoc.Y, NearRoad, DistToRoad)) continue;
		if (DistToRoad < 900.0f || DistToRoad > 4200.0f) continue;

		const FVector2D ToRoad = (NearRoad - FVector2D(BLoc.X, BLoc.Y)).GetSafeNormal();
		const FVector2D SideDir(-ToRoad.Y, ToRoad.X);
		const float StreetYaw = FMath::RadiansToDegrees(FMath::Atan2(ToRoad.Y, ToRoad.X));
		const bool bInVillage = (FVector2D::DistSquared(FVector2D(BLoc.X, BLoc.Y), FVector2D(-845000.f, 425000.f)) < 135000.f * 135000.f)
			|| (FVector2D::DistSquared(FVector2D(BLoc.X, BLoc.Y), FVector2D(522000.f, -552000.f)) < 115000.f * 115000.f)
			|| (FVector2D::DistSquared(FVector2D(BLoc.X, BLoc.Y), FVector2D(-285000.f, 255000.f)) < 95000.f * 95000.f);

		// 0. Concrete retaining plinth under steep hillside buildings (prevents floating/buried windows on Queenstown Hill!)
		if (PlinthHISM)
		{
			FVector HLoc, HNorm;
			if (TraceTerrain(BLoc.X, BLoc.Y, HLoc, HNorm) && HNorm.Z < 0.94f)
			{
				PlinthHISM->AddInstance(FTransform(FRotator(0.f, BuildingYawsDeg[i], 0.f), FVector(BLoc.X, BLoc.Y, HLoc.Z + 18.0f), FVector(1.12f, 1.12f, 1.0f)), true);
				++Total;
			}
		}

		// 1. Weathered concrete residential driveway strictly on flat urban lots (check BOTH ends -> NEVER pokes out onto a highway!)
		if (DriveHISM && bInVillage && DistToRoad > 1150.0f && DistToRoad < 2800.0f)
		{
			const float DriveMid = DistToRoad * 0.52f;
			const float DX = BLoc.X + ToRoad.X * DriveMid;
			const float DY = BLoc.Y + ToRoad.Y * DriveMid;
			const float FrontX = DX + ToRoad.X * 420.0f;
			const float FrontY = DY + ToRoad.Y * 420.0f;
			FVector DLoc, DNorm;
			if (!IsNearAnyRoad(DX, DY, 760.0f) && !IsNearAnyRoad(FrontX, FrontY, 640.0f) && TraceTerrain(DX, DY, DLoc, DNorm) && DNorm.Z > 0.90f)
			{
				const FQuat AlignQ = FQuat::FindBetweenNormals(FVector::UpVector, DNorm);
				const FQuat YawQ(FVector::UpVector, FMath::DegreesToRadians(StreetYaw));
				DriveHISM->AddInstance(FTransform((AlignQ * YawQ).Rotator(), DLoc + FVector(0.f, 0.f, 2.f), FVector(0.88f, 1.0f, 1.0f)), true);
				++Total;

				// Park a sleek modern 4-wheeled coupe (SM_SportsCar) in ~38% of flat urban driveways!
				if (CarBodyHISM && CarWheelHISM && Rng.FRand() < 0.38f && DNorm.Z > 0.92f)
				{
					const float CarYaw = StreetYaw + (Rng.FRand() < 0.5f ? 0.0f : 180.0f);
					const FQuat CarQ = FQuat::FindBetweenNormals(FVector::UpVector, DNorm) * FQuat(FVector::UpVector, FMath::DegreesToRadians(CarYaw));
					const FVector CarPos = DLoc + FVector(0.f, 0.f, 12.f);
					CarBodyHISM->AddInstance(FTransform(CarQ.Rotator(), CarPos, FVector(1.0f)), true);
					for (int32 wi = 0; wi < 4; ++wi)
					{
						const FVector WPos = CarPos + CarQ.RotateVector(CoupeWheelOffsets[wi]);
						const FQuat WRot = CarQ * FQuat(FVector::UpVector, (CoupeWheelOffsets[wi].Y < 0.f) ? PI : 0.0f);
						CarWheelHISM->AddInstance(FTransform(WRot.Rotator(), WPos, FVector(1.0f)), true);
					}
					++Total;
				}
			}
		}

		// 2. Clean residential yard boundary hedges (removed orphaned 1-panel disconnected wooden fence stubs!)
		const float FrontDist = FMath::Max(720.0f, DistToRoad - 720.0f);

		// 3. Lush manicured garden hedges & street-side shrubs flanking each residential lot cleanly behind the footpath!
		for (float SideSign : {-1.0f, 1.0f})
		{
			for (int32 hIdx = 0; hIdx < 2; ++hIdx)
			{
				const float FX = BLoc.X + ToRoad.X * (FrontDist - hIdx * 170.0f) + SideDir.X * (SideSign * (320.0f + hIdx * 240.0f));
				const float FY = BLoc.Y + ToRoad.Y * (FrontDist - hIdx * 170.0f) + SideDir.Y * (SideSign * (320.0f + hIdx * 240.0f));
				FVector FLoc, FNorm;
				if (!IsNearAnyRoad(FX, FY, 680.0f) && TraceTerrain(FX, FY, FLoc, FNorm) && FNorm.Z > 0.76f)
				{
					if (HedgeHISMs.Num() > 0 && Rng.FRand() < 0.78f)
					{
						auto* HH = HedgeHISMs[Rng.RandRange(0, HedgeHISMs.Num() - 1)];
						const float HS = Rng.FRandRange(1.25f, 2.05f);
						HH->AddInstance(FTransform(FRotator(0.f, Rng.FRandRange(0.f, 360.f), 0.f), FLoc - FVector(0.f, 0.f, 10.f), FVector(HS)), true);
						++Total;
					}
				}
			}
		}

		// 4. Real CC0 Poly Haven urban street furniture (benches, bins, hydrants, utility poles) strictly inside real NZ towns!
		if (bInVillage && PropHISMs.Num() > 0 && Rng.FRand() < 0.48f)
		{
			const float PropDist = FMath::Max(640.0f, DistToRoad - 630.0f);
			const float SideOff = Rng.FRandRange(-360.0f, 360.0f);
			const float PX = BLoc.X + ToRoad.X * PropDist + SideDir.X * SideOff;
			const float PY = BLoc.Y + ToRoad.Y * PropDist + SideDir.Y * SideOff;
			FVector PLoc, PNorm;
			if (!IsNearAnyRoad(PX, PY, 590.0f) && TraceTerrain(PX, PY, PLoc, PNorm) && PNorm.Z > 0.85f)
			{
				auto* PH = PropHISMs[Rng.RandRange(0, PropHISMs.Num() - 1)];
				PH->AddInstance(FTransform(FRotator(0.f, StreetYaw + 90.0f, 0.f), PLoc - FVector(0.f, 0.f, 4.f), FVector(1.0f)), true);
				++Total;
			}
		}
	}

	UE_LOG(LogTemp, Display, TEXT("[NZLandscapeBuilder] Spawned %d terrain-snapped town driveways, property fences, plinths, hedges, urban props & 4-wheeled parked cars!"), Total);
	return Total;
#else
	return 0;
#endif
}

void UNZLandscapeBuilder::BakeReflectionCaptures(UObject* WorldContextObject)
{
#if WITH_EDITOR
	if (!WorldContextObject) return;
	UWorld* World = WorldContextObject->GetWorld();
	if (!World) return;
	FAssetCompilingManager::Get().FinishAllCompilation();
	USkyLightComponent::UpdateSkyCaptureContents(World);
	UReflectionCaptureComponent::UpdateReflectionCaptureContents(World, TEXT("NZDriveBake"), false, false, false);
	UE_LOG(LogTemp, Display, TEXT("[NZLandscapeBuilder] Baked SkyLight + SphereReflectionCaptures for real mountain/lake reflections!"));
#endif
}
