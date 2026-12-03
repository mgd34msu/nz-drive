// NZ-Drive world streaming (World Partition) helpers. Owner: world-streaming agent.
#include "World/NZStreamingLibrary.h"
#include "World/NZStreamingSubsystem.h"

#include "Engine/World.h"
#include "Engine/Engine.h"
#include "Engine/StaticMesh.h"
#include "Engine/Texture2D.h"
#include "EngineUtils.h"
#include "ContentStreaming.h"
#include "GameFramework/WorldSettings.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/HierarchicalInstancedStaticMeshComponent.h"
#include "Components/InstancedSkinnedMeshComponent.h"
#include "Components/SplineMeshComponent.h"
#include "Components/SplineComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/SceneComponent.h"
#include "Materials/MaterialInterface.h"
#include "WorldPartition/WorldPartition.h"
#include "WorldPartition/WorldPartitionSubsystem.h"
#include "WorldPartition/WorldPartitionRuntimeSpatialHash.h"
#include "WorldPartition/WorldPartitionEditorSpatialHash.h"
#include "WorldPartition/WorldPartitionStreamingSource.h"
#include "WorldPartition/HLOD/HLODLayer.h"
#include "Landscape.h"
#include "LandscapeProxy.h"
#include "LandscapeStreamingProxy.h"
#include "LandscapeComponent.h"
#include "LandscapeInfo.h"
#include "LandscapeEditTypes.h"
#include "Misc/Paths.h"
#include "UObject/Package.h"
#include "UObject/UObjectIterator.h"
#include "HAL/PlatformTime.h"
#include "Misc/App.h"
#include "Misc/PackageName.h"
#include "Misc/FileHelper.h"
#include "IImageWrapper.h"
#include "IImageWrapperModule.h"
#include "Modules/ModuleManager.h"
#include "Engine/CollisionProfile.h"
#include "HAL/IConsoleManager.h"

#if WITH_EDITOR
#include "LandscapeConfigHelper.h"
#include "AssetRegistry/AssetRegistryModule.h"
#endif

DEFINE_LOG_CATEGORY_STATIC(LogNZStreaming, Log, All);

namespace NZStreamingPrivate
{
	static UWorld* WorldOf(UObject* Ctx)
	{
		return (GEngine && Ctx) ? GEngine->GetWorldFromContextObject(Ctx, EGetWorldErrorMode::LogAndReturnNull) : nullptr;
	}

	template <typename T>
	static bool SetPropValue(UObject* Obj, const TCHAR* Name, const T& Value)
	{
		if (!Obj) return false;
		FProperty* P = Obj->GetClass()->FindPropertyByName(FName(Name));
		if (!P) { UE_LOG(LogNZStreaming, Warning, TEXT("property %s not found on %s"), Name, *Obj->GetClass()->GetName()); return false; }
		T* Ptr = P->ContainerPtrToValuePtr<T>(Obj);
		*Ptr = Value;
		return true;
	}

	static bool SetBoolProp(UObject* Obj, const TCHAR* Name, bool bValue)
	{
		FBoolProperty* P = Obj ? FindFProperty<FBoolProperty>(Obj->GetClass(), FName(Name)) : nullptr;
		if (!P) { UE_LOG(LogNZStreaming, Warning, TEXT("bool property %s not found"), Name); return false; }
		P->SetPropertyValue_InContainer(Obj, bValue);
		return true;
	}

	static FIntPoint CellOf(const FVector& P, double Cell, const FVector2D& Origin)
	{
		return FIntPoint(FMath::FloorToInt((P.X - Origin.X) / Cell), FMath::FloorToInt((P.Y - Origin.Y) / Cell));
	}

#if WITH_EDITOR
	static USceneComponent* MakeRoot(AActor* A, const TCHAR* Name)
	{
		USceneComponent* Root = NewObject<USceneComponent>(A, Name, RF_Transactional);
		Root->Mobility = EComponentMobility::Static;
		A->SetRootComponent(Root);
		A->AddInstanceComponent(Root);
		Root->RegisterComponent();
		return Root;
	}
#endif
}
using namespace NZStreamingPrivate;

// ---------------------------------------------------------------------------------------------------------------
bool UNZStreamingLibrary::ConfigureWorldPartition(UObject* WorldContextObject, const TArray<FNZStreamingGridSpec>& Grids)
{
#if WITH_EDITOR
	UWorld* World = WorldOf(WorldContextObject);
	if (!World || Grids.Num() == 0) return false;

	UWorldPartition* WP = World->GetWorldPartition();
	if (!WP)
	{
		WP = UWorldPartition::CreateOrRepairWorldPartition(World->GetWorldSettings(), UWorldPartitionEditorSpatialHash::StaticClass(), UWorldPartitionRuntimeSpatialHash::StaticClass());
	}
	if (!WP) { UE_LOG(LogNZStreaming, Error, TEXT("ConfigureWorldPartition: no world partition")); return false; }

	if (!WP->RuntimeHash || !WP->RuntimeHash->IsA<UWorldPartitionRuntimeSpatialHash>())
	{
		WP->SetRuntimeHashClass(UWorldPartitionRuntimeSpatialHash::StaticClass());
	}
	UWorldPartitionRuntimeSpatialHash* Hash = Cast<UWorldPartitionRuntimeSpatialHash>(WP->RuntimeHash);
	if (!Hash) { UE_LOG(LogNZStreaming, Error, TEXT("ConfigureWorldPartition: runtime hash is not a spatial hash")); return false; }

	Hash->Modify();
	TArray<FSpatialHashRuntimeGrid> NewGrids;
	for (const FNZStreamingGridSpec& S : Grids)
	{
		FSpatialHashRuntimeGrid G;
		G.GridName = S.Name;
		G.CellSize = S.CellSizeCm;
		G.LoadingRange = S.LoadingRangeCm;
		G.Origin = S.OriginCm;
		G.bBlockOnSlowStreaming = S.bBlockOnSlowStreaming;
		G.Priority = S.Priority;
		G.DebugColor = FLinearColor::MakeRandomSeededColor(GetTypeHash(S.Name));
		NewGrids.Add(G);
	}
	FProperty* GridsProp = Hash->GetClass()->FindPropertyByName(TEXT("Grids"));
	if (!GridsProp) { UE_LOG(LogNZStreaming, Error, TEXT("Grids property missing")); return false; }
	*GridsProp->ContainerPtrToValuePtr<TArray<FSpatialHashRuntimeGrid>>(Hash) = NewGrids;

	SetPropValue<EWorldPartitionCVarProjectDefaultOverride>(Hash, TEXT("UseAlignedGridLevels"), EWorldPartitionCVarProjectDefaultOverride::Enabled);
	SetPropValue<EWorldPartitionCVarProjectDefaultOverride>(Hash, TEXT("SnapNonAlignedGridLevelsToLowerLevels"), EWorldPartitionCVarProjectDefaultOverride::Disabled);
	SetPropValue<EWorldPartitionCVarProjectDefaultOverride>(Hash, TEXT("PlaceSmallActorsUsingLocation"), EWorldPartitionCVarProjectDefaultOverride::Enabled);
	SetPropValue<EWorldPartitionCVarProjectDefaultOverride>(Hash, TEXT("PlacePartitionActorsUsingLocation"), EWorldPartitionCVarProjectDefaultOverride::Enabled);

	WP->Modify();
	WP->bEnableStreaming = true;
	WP->SetDefaultHLODLayer(nullptr);  // no implicit HLOD: kinds choose their layer explicitly

	UE_LOG(LogNZStreaming, Display, TEXT("ConfigureWorldPartition: %d grids on %s"), NewGrids.Num(), *World->GetName());
	for (const FSpatialHashRuntimeGrid& G : NewGrids)
	{
		UE_LOG(LogNZStreaming, Display, TEXT("  grid %s cell=%d range=%.0f origin=(%.1f, %.1f) block=%d"), *G.GridName.ToString(), G.CellSize, G.LoadingRange, G.Origin.X, G.Origin.Y, G.bBlockOnSlowStreaming ? 1 : 0);
	}
	return true;
#else
	return false;
#endif
}

// ---------------------------------------------------------------------------------------------------------------
bool UNZStreamingLibrary::SetActorStreaming(AActor* Actor, FName RuntimeGrid, bool bSpatiallyLoaded, UHLODLayer* HLODLayer, FName FolderPath)
{
#if WITH_EDITOR
	if (!Actor) return false;
	Actor->Modify();
	Actor->SetRuntimeGrid(RuntimeGrid == FName(TEXT("None")) ? NAME_None : RuntimeGrid);
	Actor->SetIsSpatiallyLoaded(bSpatiallyLoaded);
	Actor->SetHLODLayer(HLODLayer);
	if (!FolderPath.IsNone())
	{
		Actor->SetFolderPath(FolderPath);
	}
	return true;
#else
	return false;
#endif
}

// ---------------------------------------------------------------------------------------------------------------
AActor* UNZStreamingLibrary::SpawnInstancedActor(UObject* WorldContextObject, UStaticMesh* Mesh, const TArray<UMaterialInterface*>& Materials,
	const TArray<FTransform>& Transforms, const FString& Label, float CullDistanceCm, bool bCollision, bool bCastShadow, bool bHierarchical)
{
#if WITH_EDITOR
	UWorld* World = WorldOf(WorldContextObject);
	if (!World || !Mesh || Transforms.Num() == 0) return nullptr;

	FBox Box(ForceInit);
	for (const FTransform& T : Transforms) Box += T.GetLocation();
	const FVector Centre = Box.GetCenter();

	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	AActor* Host = World->SpawnActor<AActor>(AActor::StaticClass(), FTransform(Centre), SP);
	if (!Host) return nullptr;
	Host->SetActorLabel(Label);
	MakeRoot(Host, TEXT("Root"));

	UInstancedStaticMeshComponent* C = bHierarchical
		? NewObject<UHierarchicalInstancedStaticMeshComponent>(Host, TEXT("Instances"), RF_Transactional)
		: NewObject<UInstancedStaticMeshComponent>(Host, TEXT("Instances"), RF_Transactional);
	C->SetStaticMesh(Mesh);
	for (int32 i = 0; i < Materials.Num(); ++i)
	{
		if (Materials[i]) C->SetMaterial(i, Materials[i]);
	}
	C->SetMobility(EComponentMobility::Static);
	C->SetCastShadow(bCastShadow);
	if (!bCollision)
	{
		C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		C->SetCollisionProfileName(UCollisionProfile::NoCollision_ProfileName);
	}
	if (CullDistanceCm > 0.f)
	{
		C->InstanceEndCullDistance = (int32)CullDistanceCm;
		C->InstanceStartCullDistance = (int32)(CullDistanceCm * 0.8f);
		C->LDMaxDrawDistance = CullDistanceCm;
	}
	C->SetupAttachment(Host->GetRootComponent());
	Host->AddInstanceComponent(C);
	C->RegisterComponent();
	C->AddInstances(Transforms, false, /*bWorldSpace*/ true);
	return Host;
#else
	return nullptr;
#endif
}

// ---------------------------------------------------------------------------------------------------------------
TArray<AActor*> UNZStreamingLibrary::SplitActorForStreaming(AActor* Src, float CellSizeCm, FVector2D OriginCm, UHLODLayer* HLODLayer, FName RuntimeGrid, FName FolderPrefix)
{
	TArray<AActor*> Out;
#if WITH_EDITOR
	if (!Src || CellSizeCm <= 0.f) return Out;
	UWorld* World = Src->GetWorld();
	const double Cell = CellSizeCm;
	const FString BaseLabel = Src->GetActorLabel();
	const FString Folder = FolderPrefix.ToString();

	auto KeyOf = [&](const FIntPoint& C) { return FString::Printf(TEXT("%s_x%d_y%d"), *RuntimeGrid.ToString(), C.X, C.Y); };

	// Small enough already: register as is.
	const FBox SrcBox = Src->GetComponentsBoundingBox(true);
	if (SrcBox.IsValid)
	{
		const FVector Size = SrcBox.GetSize();
		const FIntPoint C0 = CellOf(SrcBox.GetCenter(), Cell, OriginCm);
		bool bSimple = Size.X <= Cell * 1.1 && Size.Y <= Cell * 1.1;
		// any instanced component spanning several cells must still be split even if the actor is small
		if (bSimple)
		{
			TInlineComponentArray<UInstancedStaticMeshComponent*> Isms(Src);
			for (UInstancedStaticMeshComponent* I : Isms)
			{
				const FBox B = I->Bounds.GetBox();
				if (B.GetSize().X > Cell * 1.1 || B.GetSize().Y > Cell * 1.1) { bSimple = false; break; }
			}
		}
		if (bSimple)
		{
			SetActorStreaming(Src, RuntimeGrid, true, HLODLayer, FName(*(Folder + TEXT("/") + KeyOf(C0))));
			Out.Add(Src);
			return Out;
		}
	}

	TMap<FIntPoint, AActor*> CellActors;
	auto GetCellActor = [&](const FIntPoint& C) -> AActor*
	{
		if (AActor** Found = CellActors.Find(C)) return *Found;
		const FVector Centre(OriginCm.X + (C.X + 0.5) * Cell, OriginCm.Y + (C.Y + 0.5) * Cell, Src->GetActorLocation().Z);
		FActorSpawnParameters SP;
		SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
		AActor* A = World->SpawnActor<AActor>(AActor::StaticClass(), FTransform(Centre), SP);
		A->SetActorLabel(BaseLabel + TEXT("_") + KeyOf(C));
		MakeRoot(A, TEXT("Root"));
		SetActorStreaming(A, RuntimeGrid, true, HLODLayer, FName(*(Folder + TEXT("/") + KeyOf(C))));
		CellActors.Add(C, A);
		Out.Add(A);
		return A;
	};

	auto Adopt = [](AActor* A, USceneComponent* NewC)
	{
		NewC->CreationMethod = EComponentCreationMethod::Instance;
		NewC->SetupAttachment(A->GetRootComponent());
		A->AddInstanceComponent(NewC);
	};

	int64 MovedInstances = 0, MovedComponents = 0;
	TInlineComponentArray<UActorComponent*> Comps(Src);
	for (UActorComponent* AC : Comps)
	{
		if (!IsValid(AC)) continue;
		if (AC == Src->GetRootComponent()) continue;  // the root stays (it anchors gameplay data)

		if (UInstancedStaticMeshComponent* Ism = Cast<UInstancedStaticMeshComponent>(AC))
		{
			const int32 N = Ism->GetInstanceCount();
			const int32 NumCustom = Ism->NumCustomDataFloats;
			TArray<FTransform> Xf; Xf.SetNum(N);
			for (int32 i = 0; i < N; ++i) Ism->GetInstanceTransform(i, Xf[i], /*bWorldSpace*/ true);
			TArray<float> Custom = Ism->PerInstanceSMCustomData;
			TMap<FIntPoint, TArray<int32>> Buckets;
			for (int32 i = 0; i < N; ++i) Buckets.FindOrAdd(CellOf(Xf[i].GetLocation(), Cell, OriginCm)).Add(i);

			Ism->ClearInstances();  // so duplicates start empty (no O(N x cells) copies)
			for (auto& [C, Idx] : Buckets)
			{
				AActor* A = GetCellActor(C);
				UInstancedStaticMeshComponent* NewC = DuplicateObject<UInstancedStaticMeshComponent>(Ism, A, MakeUniqueObjectName(A, Ism->GetClass(), Ism->GetFName()));
				NewC->ClearInstances();
				Adopt(A, NewC);
				NewC->SetRelativeTransform(FTransform::Identity);
				NewC->RegisterComponent();
				TArray<FTransform> BX; BX.Reserve(Idx.Num());
				for (int32 i : Idx) BX.Add(Xf[i]);
				NewC->AddInstances(BX, false, /*bWorldSpace*/ true);
				if (NumCustom > 0 && Custom.Num() >= N * NumCustom)
				{
					NewC->SetNumCustomDataFloats(NumCustom);
					for (int32 k = 0; k < Idx.Num(); ++k)
					{
						NewC->SetCustomData(k, TArrayView<const float>(Custom.GetData() + Idx[k] * NumCustom, NumCustom));
					}
				}
				if (UHierarchicalInstancedStaticMeshComponent* H = Cast<UHierarchicalInstancedStaticMeshComponent>(NewC))
				{
					H->BuildTreeIfOutdated(/*Async*/ false, /*ForceUpdate*/ true);  // drop the bounds copied from the source
				}
				NewC->UpdateBounds();
				MovedInstances += Idx.Num();
			}
			Ism->DestroyComponent();
			continue;
		}

		if (UInstancedSkinnedMeshComponent* Isk = Cast<UInstancedSkinnedMeshComponent>(AC))
		{
			const TArray<FSkinnedMeshInstanceData>& Data = Isk->GetInstanceData();
			const FTransform CompXf = Isk->GetComponentTransform();
			TMap<FIntPoint, TPair<TArray<FTransform>, TArray<int32>>> Buckets;
			for (const FSkinnedMeshInstanceData& D : Data)
			{
				const FTransform W = FTransform(D.Transform) * CompXf;
				auto& B = Buckets.FindOrAdd(CellOf(W.GetLocation(), Cell, OriginCm));
				B.Key.Add(W);
				B.Value.Add((int32)D.AnimationIndex);
			}
			Isk->ClearInstances();
			for (auto& [C, B] : Buckets)
			{
				AActor* A = GetCellActor(C);
				UInstancedSkinnedMeshComponent* NewC = DuplicateObject<UInstancedSkinnedMeshComponent>(Isk, A, MakeUniqueObjectName(A, Isk->GetClass(), Isk->GetFName()));
				NewC->ClearInstances();
				Adopt(A, NewC);
				NewC->SetRelativeTransform(FTransform::Identity);
				NewC->RegisterComponent();
				NewC->AddInstances(B.Key, B.Value, false, /*bWorldSpace*/ true);
				MovedInstances += B.Key.Num();
			}
			Isk->DestroyComponent();
			continue;
		}

		UPrimitiveComponent* Prim = Cast<UPrimitiveComponent>(AC);
		if (!Prim || Prim->IsA<USplineComponent>() || Prim->bIsEditorOnly) continue;
		if (Prim->GetAttachChildren().Num() > 0) continue;  // keep hierarchies intact

		const FIntPoint C = CellOf(Prim->Bounds.Origin, Cell, OriginCm);
		AActor* A = GetCellActor(C);
		const FTransform WorldXf = Prim->GetComponentTransform();
		UPrimitiveComponent* NewC = DuplicateObject<UPrimitiveComponent>(Prim, A, MakeUniqueObjectName(A, Prim->GetClass(), Prim->GetFName()));
		Adopt(A, NewC);
		NewC->SetRelativeTransform(WorldXf.GetRelativeTransform(A->GetRootComponent()->GetComponentTransform()));
		NewC->RegisterComponent();
		Prim->DestroyComponent();
		++MovedComponents;
	}

	// What is left on the source actor.
	Src->Modify();
	TInlineComponentArray<UPrimitiveComponent*> Left(Src);
	bool bHasVisual = false;
	for (UPrimitiveComponent* P : Left)
	{
		if (!P->IsA<USplineComponent>() && !P->bIsEditorOnly) { bHasVisual = true; break; }
	}
	if (!bHasVisual && Src->GetClass() == AActor::StaticClass())
	{
		World->EditorDestroyActor(Src, true);
	}
	else if (!bHasVisual)
	{
		// gameplay-only remnant (e.g. road spline + metadata, no rendering): tiny, kept always loaded
		const FBox B = Src->GetComponentsBoundingBox(true);
		const bool bFits = !B.IsValid || (B.GetSize().X <= Cell * 1.1 && B.GetSize().Y <= Cell * 1.1);
		SetActorStreaming(Src, RuntimeGrid, bFits, nullptr, FName(*(Folder + TEXT("/_data"))));
	}
	else
	{
		// a visual root that could not be split (one mesh larger than a cell): stays spatially loaded (World
		// Partition promotes it to a coarser grid level) and is reported by ValidateStreaming for its owner.
		SetActorStreaming(Src, RuntimeGrid, true, HLODLayer, FName(*(Folder + TEXT("/_toobig"))));
	}
	UE_LOG(LogNZStreaming, Display, TEXT("Split %s -> %d cell actors (%lld instances, %lld components)"), *BaseLabel, Out.Num(), MovedInstances, MovedComponents);
#endif
	return Out;
}

// ---------------------------------------------------------------------------------------------------------------
int32 UNZStreamingLibrary::PartitionLandscape(ALandscape* Landscape, int32 GridSizeInComponents, FName RuntimeGrid, UHLODLayer* HLODLayer)
{
#if WITH_EDITOR
	if (!Landscape) return 0;
	UWorld* World = Landscape->GetWorld();
	ULandscapeInfo* Info = Landscape->GetLandscapeInfo();
	if (!World || !Info) return 0;
	if (!World->GetWorldPartition())
	{
		UE_LOG(LogNZStreaming, Error, TEXT("PartitionLandscape: world is not partitioned"));
		return 0;
	}
	FLandscapeConfigHelper::PartitionLandscape(World, Info, (uint32)FMath::Max(1, GridSizeInComponents));
	int32 N = 0;
	for (TActorIterator<ALandscapeStreamingProxy> It(World); It; ++It)
	{
		if (It->GetLandscapeInfo() != Info) continue;
		SetActorStreaming(*It, RuntimeGrid, true, HLODLayer, FName(TEXT("NZ/terrain")));
		++N;
	}
	SetActorStreaming(Landscape, NAME_None, false, HLODLayer, FName(TEXT("NZ/terrain")));
	UE_LOG(LogNZStreaming, Display, TEXT("PartitionLandscape: %d streaming proxies (%dx%d components) on grid %s"), N, GridSizeInComponents, GridSizeInComponents, *RuntimeGrid.ToString());
	return N;
#else
	return 0;
#endif
}

// ---------------------------------------------------------------------------------------------------------------
UHLODLayer* UNZStreamingLibrary::EnsureHLODLayer(const FString& AssetPath, const FString& LayerType, int32 CellSizeCm, float LoadingRangeCm, bool bSpatiallyLoaded, UHLODLayer* ParentLayer)
{
#if WITH_EDITOR
	const FString PackageName = AssetPath;
	const FString AssetName = FPackageName::GetLongPackageAssetName(PackageName);
	UHLODLayer* Layer = LoadObject<UHLODLayer>(nullptr, *(PackageName + TEXT(".") + AssetName), nullptr, LOAD_NoWarn | LOAD_Quiet);
	if (!Layer)
	{
		UPackage* Pkg = CreatePackage(*PackageName);
		Layer = NewObject<UHLODLayer>(Pkg, FName(*AssetName), RF_Public | RF_Standalone | RF_Transactional);
		FAssetRegistryModule::AssetCreated(Layer);
	}
	Layer->Modify();

	EHLODLayerType Type = EHLODLayerType::MeshMerge;
	if (LayerType.Equals(TEXT("Instancing"), ESearchCase::IgnoreCase)) Type = EHLODLayerType::Instancing;
	else if (LayerType.Equals(TEXT("MeshSimplify"), ESearchCase::IgnoreCase)) Type = EHLODLayerType::MeshSimplify;
	else if (LayerType.Equals(TEXT("MeshApproximate"), ESearchCase::IgnoreCase)) Type = EHLODLayerType::MeshApproximate;

	if (Layer->GetLayerType() != Type || !Layer->GetHLODBuilderSettings())
	{
		Layer->SetLayerType(Type);
		FProperty* TypeProp = UHLODLayer::StaticClass()->FindPropertyByName(UHLODLayer::GetLayerTypePropertyName());
		FPropertyChangedEvent Ev(TypeProp, EPropertyChangeType::ValueSet);
		static_cast<UObject*>(Layer)->PostEditChangeProperty(Ev);  // recreates the builder settings for the type
	}
	SetBoolProp(Layer, TEXT("bIsSpatiallyLoaded"), bSpatiallyLoaded);
	SetPropValue<int32>(Layer, TEXT("CellSize"), CellSizeCm);
	SetPropValue<double>(Layer, TEXT("LoadingRange"), (double)LoadingRangeCm);
	Layer->SetParentLayer(ParentLayer);
	Layer->MarkPackageDirty();
	return Layer;
#else
	return nullptr;
#endif
}

// ---------------------------------------------------------------------------------------------------------------
TArray<FString> UNZStreamingLibrary::ValidateStreaming(UObject* WorldContextObject, const TArray<FName>& GridNames, const TArray<float>& MaxExtentCm)
{
	TArray<FString> Problems;
#if WITH_EDITOR
	UWorld* World = WorldOf(WorldContextObject);
	if (!World) return Problems;
	TMap<FName, float> Lim;
	for (int32 i = 0; i < GridNames.Num() && i < MaxExtentCm.Num(); ++i) Lim.Add(GridNames[i], MaxExtentCm[i]);
	const float DefLim = Lim.Contains(TEXT("Main")) ? Lim[TEXT("Main")] : 30000.f;

	for (TActorIterator<AActor> It(World); It; ++It)
	{
		AActor* A = *It;
		if (!A || A->IsA<AWorldSettings>() || A->IsEditorOnly()) continue;
		const FString Folder = A->GetFolderPath().ToString();
		if (!A->GetIsSpatiallyLoaded())
		{
			const bool bAllowed = Folder.StartsWith(TEXT("NZ/global")) || Folder.StartsWith(TEXT("NZ/far")) || Folder.EndsWith(TEXT("/_data"))
				|| A->IsA<ALandscape>() || A->GetClass()->GetName().Contains(TEXT("WorldDataLayers")) || A->GetClass()->GetName().Contains(TEXT("WorldPartition"));
			if (!bAllowed)
			{
				Problems.Add(FString::Printf(TEXT("ALWAYS-LOADED %s (%s) folder='%s'"), *A->GetActorLabel(), *A->GetClass()->GetName(), *Folder));
			}
			continue;
		}
		const FBox B = A->GetComponentsBoundingBox(true);
		if (!B.IsValid) continue;
		const float L = Lim.Contains(A->GetRuntimeGrid()) ? Lim[A->GetRuntimeGrid()] : DefLim;
		const FVector S = B.GetSize();
		if (S.X > L || S.Y > L)
		{
			Problems.Add(FString::Printf(TEXT("TOO-BIG %s (%s) grid=%s %.0fx%.0f m (limit %.0f m)"), *A->GetActorLabel(), *A->GetClass()->GetName(), *A->GetRuntimeGrid().ToString(), S.X / 100.0, S.Y / 100.0, L / 100.0));
		}
		if (Folder.IsEmpty() || !Folder.StartsWith(TEXT("NZ/")))
		{
			Problems.Add(FString::Printf(TEXT("UNREGISTERED %s (%s) folder='%s'"), *A->GetActorLabel(), *A->GetClass()->GetName(), *Folder));
		}
	}
#endif
	return Problems;
}

// ---------------------------------------------------------------------------------------------------------------
FString UNZStreamingLibrary::DescribeLoadedWorld(UObject* WorldContextObject)
{
	UWorld* World = WorldOf(WorldContextObject);
	if (!World) return TEXT("no world");
	int64 Actors = 0, Prims = 0, SMC = 0, SplineMesh = 0, IsmComps = 0, IsmInst = 0, IskComps = 0, IskInst = 0, LandComps = 0, Proxies = 0;
	TSet<const UStaticMesh*> Meshes;
	TMap<FString, int32> ByClass;
	for (TActorIterator<AActor> It(World); It; ++It)
	{
		++Actors;
		ByClass.FindOrAdd(It->GetClass()->GetName())++;
		if (It->IsA<ALandscapeProxy>()) ++Proxies;
		TInlineComponentArray<UPrimitiveComponent*> Ps(*It);
		for (UPrimitiveComponent* P : Ps)
		{
			++Prims;
			if (UInstancedStaticMeshComponent* I = Cast<UInstancedStaticMeshComponent>(P)) { ++IsmComps; IsmInst += I->GetInstanceCount(); if (I->GetStaticMesh()) Meshes.Add(I->GetStaticMesh()); }
			else if (UInstancedSkinnedMeshComponent* K = Cast<UInstancedSkinnedMeshComponent>(P)) { ++IskComps; IskInst += K->GetInstanceCount(); }
			else if (USplineMeshComponent* Sp = Cast<USplineMeshComponent>(P)) { ++SplineMesh; if (Sp->GetStaticMesh()) Meshes.Add(Sp->GetStaticMesh()); }
			else if (UStaticMeshComponent* S = Cast<UStaticMeshComponent>(P)) { ++SMC; if (S->GetStaticMesh()) Meshes.Add(S->GetStaticMesh()); }
			else if (P->IsA<ULandscapeComponent>()) ++LandComps;
		}
	}
	int64 MeshBytes = 0, NaniteMeshes = 0;
	for (const UStaticMesh* M : Meshes)
	{
		MeshBytes += const_cast<UStaticMesh*>(M)->GetResourceSizeBytes(EResourceSizeMode::Exclusive);
		if (M->HasValidNaniteData()) ++NaniteMeshes;
	}
	int64 TexCount = 0, TexBytes = 0;
	for (TObjectIterator<UTexture2D> It; It; ++It)
	{
		++TexCount;
		TexBytes += It->CalcTextureMemorySizeEnum(TMC_ResidentMips);
	}
	ByClass.ValueSort([](int32 A, int32 B) { return A > B; });
	FString Top;
	int32 k = 0;
	for (auto& [Cls, Cnt] : ByClass) { if (k++ >= 12) break; Top += FString::Printf(TEXT("%s=%d "), *Cls, Cnt); }
	int32 LoadedLevels = 0;
	for (ULevel* L : World->GetLevels()) if (L) ++LoadedLevels;
	return FString::Printf(TEXT("actors=%lld levels=%d prims=%lld smc=%lld splinemesh=%lld ism_comps=%lld ism_inst=%lld isk_comps=%lld isk_inst=%lld landscape_proxies=%lld landscape_comps=%lld unique_meshes=%d nanite_meshes=%lld mesh_cpu_mb=%.1f tex2d=%lld tex_resident_mb=%.1f | %s"),
		Actors, LoadedLevels, Prims, SMC, SplineMesh, IsmComps, IsmInst, IskComps, IskInst, Proxies, LandComps, Meshes.Num(), NaniteMeshes, MeshBytes / 1048576.0, TexCount, TexBytes / 1048576.0, *Top);
}

// ---------------------------------------------------------------------------------------------------------------
bool UNZStreamingLibrary::IsStreamingCompleteAt(UObject* WorldContextObject, FVector LocationCm, float RadiusCm)
{
	UWorld* World = WorldOf(WorldContextObject);
	if (!World || !World->GetWorldPartition() || !World->IsGameWorld()) return true;
	UWorldPartitionSubsystem* WPS = World->GetSubsystem<UWorldPartitionSubsystem>();
	if (!WPS) return true;
	FWorldPartitionStreamingQuerySource Q(LocationCm);
	Q.Radius = RadiusCm;
	Q.bUseGridLoadingRange = false;
	Q.bSpatialQuery = true;
	TArray<FWorldPartitionStreamingQuerySource> Qs{ Q };
	return WPS->IsStreamingCompleted(EWorldPartitionRuntimeCellState::Activated, Qs, /*bExactState*/ false);
}

bool UNZStreamingLibrary::FlushStreamingAt(UObject* WorldContextObject, FVector LocationCm, float RadiusCm, float TimeoutSeconds)
{
	UWorld* World = WorldOf(WorldContextObject);
	if (!World) return false;
	const double T0 = FPlatformTime::Seconds();
	bool bDone = true;
	if (World->GetWorldPartition() && World->IsGameWorld())
	{
		if (UNZStreamingSubsystem* S = World->GetSubsystem<UNZStreamingSubsystem>())
		{
			S->AddPrestreamPoint(LocationCm, 15.f);
		}
		bDone = false;
		while (FPlatformTime::Seconds() - T0 < TimeoutSeconds)
		{
			World->UpdateLevelStreaming();
			if (GEngine) GEngine->BlockTillLevelStreamingCompleted(World);
			if (IsStreamingCompleteAt(World, LocationCm, RadiusCm)) { bDone = true; break; }
		}
	}
	IStreamingManager::Get().StreamAllResources(FMath::Max(1.0f, TimeoutSeconds - (float)(FPlatformTime::Seconds() - T0)));
	UE_LOG(LogNZStreaming, Display, TEXT("FlushStreamingAt (%.0f, %.0f): %s in %.2f s"), LocationCm.X, LocationCm.Y, bDone ? TEXT("complete") : TEXT("TIMEOUT"), FPlatformTime::Seconds() - T0);
	return bDone;
}

// ---------------------------------------------------------------------------------------------------------------
ALandscape* UNZStreamingLibrary::ImportLandscapeRegion(UObject* WorldContextObject, const FString& HeightmapPngPath, FVector LocationCm, FVector Scale,
	UMaterialInterface* LandscapeMaterial, int32 SectionQuads, int32 NumSubsections, FVector2D MinCm, FVector2D MaxCm,
	int32 CollisionMipLevel, float LOD0ScreenSize, float LODDistributionSetting)
{
#if WITH_EDITOR
	UWorld* World = WorldOf(WorldContextObject);
	if (!World) return nullptr;
	TArray<uint8> Compressed;
	if (!FFileHelper::LoadFileToArray(Compressed, *HeightmapPngPath)) { UE_LOG(LogNZStreaming, Error, TEXT("ImportLandscapeRegion: cannot read %s"), *HeightmapPngPath); return nullptr; }
	IImageWrapperModule& ImgMod = FModuleManager::LoadModuleChecked<IImageWrapperModule>(FName("ImageWrapper"));
	TSharedPtr<IImageWrapper> Wrapper = ImgMod.CreateImageWrapper(EImageFormat::PNG);
	if (!Wrapper.IsValid() || !Wrapper->SetCompressed(Compressed.GetData(), Compressed.Num())) return nullptr;
	const int32 W = Wrapper->GetWidth(), H = Wrapper->GetHeight();
	TArray64<uint8> Raw;
	if (!Wrapper->GetRaw(ERGBFormat::Gray, 16, Raw) || Raw.Num() != (int64)W * H * 2) { UE_LOG(LogNZStreaming, Error, TEXT("ImportLandscapeRegion: not a 16-bit gray PNG")); return nullptr; }
	const uint16* Src = reinterpret_cast<const uint16*>(Raw.GetData());

	const int32 CompQuads = FMath::Max(1, SectionQuads * NumSubsections);
	const double HalfX = (W - 1) * Scale.X * 0.5, HalfY = (H - 1) * Scale.Y * 0.5;
	const FVector Corner(LocationCm.X - HalfX, LocationCm.Y - HalfY, LocationCm.Z);
	auto ToQuad = [&](double Cm, double CornerCm, double S) { return (Cm - CornerCm) / S; };
	const int32 MaxCompX = (W - 1) / CompQuads, MaxCompY = (H - 1) / CompQuads;
	const int32 C0X = FMath::Clamp(FMath::FloorToInt(ToQuad(MinCm.X, Corner.X, Scale.X) / CompQuads), 0, MaxCompX - 1);
	const int32 C0Y = FMath::Clamp(FMath::FloorToInt(ToQuad(MinCm.Y, Corner.Y, Scale.Y) / CompQuads), 0, MaxCompY - 1);
	const int32 C1X = FMath::Clamp(FMath::CeilToInt(ToQuad(MaxCm.X, Corner.X, Scale.X) / CompQuads), C0X + 1, MaxCompX);
	const int32 C1Y = FMath::Clamp(FMath::CeilToInt(ToQuad(MaxCm.Y, Corner.Y, Scale.Y) / CompQuads), C0Y + 1, MaxCompY);
	const int32 MinX = C0X * CompQuads, MinY = C0Y * CompQuads, MaxX = C1X * CompQuads, MaxY = C1Y * CompQuads;
	const int32 RW = MaxX - MinX + 1, RH = MaxY - MinY + 1;

	TArray<uint16> Heights;
	Heights.SetNumUninitialized(RW * RH);
	for (int32 y = 0; y < RH; ++y)
	{
		FMemory::Memcpy(Heights.GetData() + (int64)y * RW, Src + (int64)(MinY + y) * W + MinX, RW * sizeof(uint16));
	}
	Raw.Empty();

	ALandscape* Landscape = World->SpawnActor<ALandscape>(ALandscape::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator);
	if (!Landscape) return nullptr;
	Landscape->SetActorLabel(TEXT("Landscape_Scratch_Region"));
	Landscape->SetActorLocationAndRotation(Corner, FRotator::ZeroRotator);
	Landscape->SetActorScale3D(Scale);
	if (LandscapeMaterial) Landscape->LandscapeMaterial = LandscapeMaterial;
	Landscape->CollisionMipLevel = FMath::Clamp(CollisionMipLevel, 0, 5);
	Landscape->SimpleCollisionMipLevel = FMath::Clamp(CollisionMipLevel, 0, 5);
	Landscape->LOD0ScreenSize = LOD0ScreenSize;
	Landscape->LODDistributionSetting = LODDistributionSetting;

	TMap<FGuid, TArray<uint16>> HeightData;
	HeightData.Add(FGuid(), MoveTemp(Heights));
	TMap<FGuid, TArray<FLandscapeImportLayerInfo>> Layers;
	Layers.Add(FGuid(), TArray<FLandscapeImportLayerInfo>());
	// Import at the region's own landscape coordinates: section bases (and so landscape-UV materials) match the full map.
	Landscape->Import(FGuid::NewGuid(), MinX, MinY, MaxX, MaxY, NumSubsections, SectionQuads, HeightData,
		*HeightmapPngPath, Layers, ELandscapeImportAlphamapType::Additive, TArrayView<const FLandscapeLayer>());
	Landscape->SetActorLocationAndRotation(Corner, FRotator::ZeroRotator);
	Landscape->SetActorScale3D(Scale);
	Landscape->StaticLightingLOD = 0;
	Landscape->PostEditChange();
	UE_LOG(LogNZStreaming, Display, TEXT("ImportLandscapeRegion: %s quads [%d..%d]x[%d..%d] of %dx%d (%d components)"), *FPaths::GetCleanFilename(HeightmapPngPath), MinX, MaxX, MinY, MaxY, W, H, Landscape->LandscapeComponents.Num());
	return Landscape;
#else
	return nullptr;
#endif
}

// ---------------------------------------------------------------------------------------------------------------
bool UNZStreamingLibrary::CropActorToBounds(AActor* Actor, FVector2D MinCm, FVector2D MaxCm)
{
#if WITH_EDITOR
	if (!Actor || Actor->IsA<ALandscapeProxy>()) return true;
	UWorld* World = Actor->GetWorld();
	const FBox2D B(MinCm, MaxCm);
	auto Inside = [&](const FVector& P) { return B.IsInside(FVector2D(P.X, P.Y)); };
	auto Touches = [&](const FBox& Bx) { return Bx.IsValid && B.Intersect(FBox2D(FVector2D(Bx.Min), FVector2D(Bx.Max))); };

	TInlineComponentArray<UActorComponent*> Comps(Actor);
	for (UActorComponent* AC : Comps)
	{
		if (!IsValid(AC)) continue;
		if (UInstancedStaticMeshComponent* Ism = Cast<UInstancedStaticMeshComponent>(AC))
		{
			TArray<int32> Remove;
			for (int32 i = 0; i < Ism->GetInstanceCount(); ++i)
			{
				FTransform T; Ism->GetInstanceTransform(i, T, true);
				if (!Inside(T.GetLocation())) Remove.Add(i);
			}
			if (Remove.Num() == Ism->GetInstanceCount()) { if (AC != Actor->GetRootComponent()) Ism->DestroyComponent(); else Ism->ClearInstances(); }
			else if (Remove.Num())
			{
				Ism->RemoveInstances(Remove);
				if (UHierarchicalInstancedStaticMeshComponent* H = Cast<UHierarchicalInstancedStaticMeshComponent>(Ism)) H->BuildTreeIfOutdated(false, true);
				Ism->UpdateBounds();
			}
			continue;
		}
		if (UInstancedSkinnedMeshComponent* Isk = Cast<UInstancedSkinnedMeshComponent>(AC))
		{
			TArray<FTransform> Keep; TArray<int32> Anim;
			const FTransform CX = Isk->GetComponentTransform();
			for (const FSkinnedMeshInstanceData& D : Isk->GetInstanceData())
			{
				const FTransform Wt = FTransform(D.Transform) * CX;
				if (Inside(Wt.GetLocation())) { Keep.Add(Wt); Anim.Add((int32)D.AnimationIndex); }
			}
			Isk->ClearInstances();
			if (Keep.Num()) Isk->AddInstances(Keep, Anim, false, true);
			else if (AC != Actor->GetRootComponent()) Isk->DestroyComponent();
			continue;
		}
		UPrimitiveComponent* P = Cast<UPrimitiveComponent>(AC);
		if (P && AC != Actor->GetRootComponent() && !P->IsA<USplineComponent>() && P->GetAttachChildren().Num() == 0 && !Touches(P->Bounds.GetBox()))
		{
			P->DestroyComponent();
		}
	}
	// anything visible left inside?
	bool bAny = false;
	TInlineComponentArray<UPrimitiveComponent*> Left(Actor);
	for (UPrimitiveComponent* P : Left)
	{
		if (P->IsA<USplineComponent>() || P->bIsEditorOnly) continue;
		if (const UInstancedStaticMeshComponent* I = Cast<UInstancedStaticMeshComponent>(P)) { if (I->GetInstanceCount() > 0) { bAny = true; break; } continue; }
		if (const UInstancedSkinnedMeshComponent* K = Cast<UInstancedSkinnedMeshComponent>(P)) { if (K->GetInstanceCount() > 0) { bAny = true; break; } continue; }
		P->UpdateBounds();
		if (Touches(P->Bounds.GetBox())) { bAny = true; break; }
	}
	if (!bAny && World)
	{
		World->EditorDestroyActor(Actor, true);
		return false;
	}
	return true;
#else
	return true;
#endif
}
