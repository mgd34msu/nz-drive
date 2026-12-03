#include "World/NZCivilLibrary.h"

#include "Components/HierarchicalInstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "LandscapeProxy.h"
#include "Materials/MaterialInterface.h"

TArray<float> UNZCivilLibrary::ProbeGroundHeights(UObject* WorldContextObject, const TArray<FVector2D>& PointsXY, float Fallback)
{
	TArray<float> Out;
	Out.Init(Fallback, PointsXY.Num());
	UWorld* World = WorldContextObject ? WorldContextObject->GetWorld() : nullptr;
	if (!World) return Out;
	FCollisionQueryParams Params(FName(TEXT("NZCivilGround")), false);
	TArray<FHitResult> Hits;
	for (int32 i = 0; i < PointsXY.Num(); ++i)
	{
		const FVector2D& P = PointsXY[i];
		Hits.Reset();
		if (World->LineTraceMultiByChannel(Hits, FVector(P.X, P.Y, 400000.0), FVector(P.X, P.Y, -20000.0), ECC_WorldStatic, Params))
		{
			for (const FHitResult& H : Hits)
			{
				if (H.GetActor() && H.GetActor()->IsA<ALandscapeProxy>())
				{
					Out[i] = static_cast<float>(H.ImpactPoint.Z);
					break;
				}
			}
		}
	}
	return Out;
}

AActor* UNZCivilLibrary::SpawnCivilInstances(UObject* WorldContextObject, UStaticMesh* Mesh, UMaterialInterface* OverrideMaterial,
	const FString& Label, const FString& FolderPath, const TArray<FTransform>& Transforms, const TArray<float>& CustomData,
	int32 NumCustomFloats, float CullDistanceCm, bool bCastShadow, bool bCollision)
{
	UWorld* World = WorldContextObject ? WorldContextObject->GetWorld() : nullptr;
	if (!World || !Mesh || Transforms.Num() == 0) return nullptr;

	FVector Centre = FVector::ZeroVector;
	for (const FTransform& T : Transforms) Centre += T.GetLocation();
	Centre /= static_cast<double>(Transforms.Num());

	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	AActor* Host = World->SpawnActor<AActor>(AActor::StaticClass(), Centre, FRotator::ZeroRotator, SP);
	if (!Host) return nullptr;
#if WITH_EDITOR
	Host->SetActorLabel(Label);
	if (!FolderPath.IsEmpty()) Host->SetFolderPath(FName(*FolderPath));
#endif
	USceneComponent* Root = NewObject<USceneComponent>(Host, TEXT("CivilRoot"));
	Root->SetMobility(EComponentMobility::Static);
	Host->SetRootComponent(Root);
	Host->AddInstanceComponent(Root);
	Root->RegisterComponent();
	Root->SetWorldLocation(Centre);

	UHierarchicalInstancedStaticMeshComponent* H = NewObject<UHierarchicalInstancedStaticMeshComponent>(Host, TEXT("CivilHISM"));
	H->SetMobility(EComponentMobility::Static);
	H->SetStaticMesh(Mesh);
	if (OverrideMaterial) H->SetMaterial(0, OverrideMaterial);
	H->SetCastShadow(bCastShadow);
	H->bCastContactShadow = false;
	H->bAffectDistanceFieldLighting = false;
	if (bCollision)
	{
		H->SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);
		H->SetCollisionProfileName(TEXT("BlockAll"));
	}
	else
	{
		H->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	}
	H->SetCullDistances(static_cast<int32>(CullDistanceCm * 0.8f), FMath::RoundToInt(CullDistanceCm));
	H->AttachToComponent(Root, FAttachmentTransformRules::KeepRelativeTransform);
	Host->AddInstanceComponent(H);
	if (NumCustomFloats > 0) H->NumCustomDataFloats = NumCustomFloats;
	H->RegisterComponent();
	H->AddInstances(Transforms, false, true);
	if (NumCustomFloats > 0 && CustomData.Num() >= Transforms.Num() * NumCustomFloats)
	{
		for (int32 i = 0; i < Transforms.Num(); ++i)
		{
			TArrayView<const float> V(CustomData.GetData() + i * NumCustomFloats, NumCustomFloats);
			H->SetCustomData(i, V, false);
		}
		H->MarkRenderStateDirty();
	}
	return Host;
}
