// NZ-Drive vegetation and ground-cover helpers (owner: vegetation agent). See NZVegetationLibrary.h.
#include "World/NZVegetationLibrary.h"

#include "Engine/StaticMesh.h"
#include "StaticMeshResources.h"
#include "Rendering/NaniteResources.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/NaniteAssemblyData.h"
#include "Engine/EngineTypes.h"
#include "LandscapeGrassType.h"
#include "Materials/MaterialExpressionLandscapeGrassOutput.h"
#include "Materials/MaterialInterface.h"
#include "UObject/Package.h"

#if WITH_EDITOR
#include "MeshDescription.h"
#include "StaticMeshAttributes.h"
#include "ReferenceSkeleton.h"
#include "AssetRegistry/AssetRegistryModule.h"
#endif

#if WITH_EDITOR
namespace NZVeg
{
	static UStaticMesh* NewStaticMeshAsset(const FString& PackagePath, const FString& AssetName)
	{
		const FString PkgName = PackagePath / AssetName;
		UPackage* Pkg = CreatePackage(*PkgName);
		if (!Pkg) return nullptr;
		Pkg->FullyLoad();
		UStaticMesh* SM = FindObject<UStaticMesh>(Pkg, *AssetName);
		const bool bNew = (SM == nullptr);
		if (bNew)
		{
			SM = NewObject<UStaticMesh>(Pkg, *AssetName, RF_Public | RF_Standalone | RF_Transactional);
		}
		SM->PreEditChange(nullptr);
		SM->SetNumSourceModels(1);
		SM->GetSectionInfoMap().Clear();
		SM->GetOriginalSectionInfoMap().Clear();
		if (bNew)
		{
			FAssetRegistryModule::AssetCreated(SM);
		}
		return SM;
	}

	/** Section -> material index by imported slot name (sections are the polygon groups that hold triangles, in order). */
	static void MapSections(UStaticMesh* SM, const FMeshDescription& MD)
	{
		FStaticMeshConstAttributes Attr(MD);
		TPolygonGroupAttributesConstRef<FName> SlotNames = Attr.GetPolygonGroupMaterialSlotNames();
		const TArray<FStaticMaterial>& Mats = SM->GetStaticMaterials();
		int32 Section = 0;
		for (const FPolygonGroupID PG : MD.PolygonGroups().GetElementIDs())
		{
			if (MD.GetNumPolygonGroupPolygons(PG) == 0) continue;
			int32 MatIdx = INDEX_NONE;
			const FName Slot = SlotNames.IsValid() ? SlotNames[PG] : NAME_None;
			for (int32 m = 0; m < Mats.Num(); ++m)
			{
				if (Mats[m].ImportedMaterialSlotName == Slot || Mats[m].MaterialSlotName == Slot) { MatIdx = m; break; }
			}
			if (MatIdx == INDEX_NONE) MatIdx = FMath::Clamp(Section, 0, FMath::Max(0, Mats.Num() - 1));
			FMeshSectionInfo Info(MatIdx);
			SM->GetSectionInfoMap().Set(0, Section, Info);
			++Section;
		}
		SM->GetOriginalSectionInfoMap().CopyFrom(SM->GetSectionInfoMap());
	}

	static void Finish(UStaticMesh* SM, FMeshDescription&& MD, const FMeshNaniteSettings& Nanite)
	{
		{
			FStaticMeshAttributes A(MD);
			A.Register();
		}
		SM->GetNaniteSettings() = Nanite;
		SM->GetNaniteSettings().bEnabled = true;
		FMeshBuildSettings& BS = SM->GetSourceModel(0).BuildSettings;
		BS.bRecomputeNormals = false;
		BS.bRecomputeTangents = false;
		BS.bGenerateLightmapUVs = false;
		BS.bUseMikkTSpace = true;
		SM->SetLightMapCoordinateIndex(0);
		MapSections(SM, MD);
		SM->CreateMeshDescription(0, MoveTemp(MD));
		UStaticMesh::FCommitMeshDescriptionParams P;
		P.bMarkPackageDirty = true;
		P.bUseHashAsGuid = true;
		SM->CommitMeshDescription(0, P);
		SM->SetImportVersion(EImportStaticMeshVersion::LastVersion);
		SM->PostEditChange();
		SM->MarkPackageDirty();
	}
}
#endif

UStaticMesh* UNZVegetationLibrary::MakeStaticFromSkeletalAssembly(USkeletalMesh* Source, const FString& PackagePath, const FString& AssetName, FString& OutReport)
{
#if WITH_EDITOR
	if (!Source) { OutReport = TEXT("no source"); return nullptr; }
	const FMeshNaniteSettings& SrcNanite = Source->GetNaniteSettings();
	const FNaniteAssemblyData& Src = SrcNanite.NaniteAssemblyData;

	// reference pose, component space
	const FReferenceSkeleton& RS = Source->GetRefSkeleton();
	const TArray<FTransform>& Local = RS.GetRawRefBonePose();
	TArray<FTransform> CS;
	CS.SetNum(Local.Num());
	for (int32 b = 0; b < Local.Num(); ++b)
	{
		const int32 P = RS.GetRawParentIndex(b);
		CS[b] = (P >= 0 && P < b) ? Local[b] * CS[P] : Local[b];
	}

	FMeshDescription MD;
	bool bBase = false;
	if (Source->HasMeshDescription(0))
	{
		bBase = Source->CloneMeshDescription(0, MD);
	}
	int32 BaseTris = bBase ? MD.Triangles().Num() : 0;

	UStaticMesh* SM = NZVeg::NewStaticMeshAsset(PackagePath, AssetName);
	if (!SM) { OutReport = TEXT("cannot create package"); return nullptr; }

	TArray<FStaticMaterial> Mats;
	for (const FSkeletalMaterial& M : Source->GetMaterials())
	{
		Mats.Emplace(M.MaterialInterface, M.MaterialSlotName, M.ImportedMaterialSlotName);
	}
	SM->SetStaticMaterials(Mats);

	FMeshNaniteSettings Nanite = SrcNanite;
	FNaniteAssemblyData Dst;
	Dst.Parts = Src.Parts;
	int32 NBone = 0, NLocal = 0, NBad = 0;
	for (const FNaniteAssemblyNode& N : Src.Nodes)
	{
		FTransform T(N.Transform);
		if (N.TransformSpace == ENaniteAssemblyNodeTransformSpace::BoneRelative)
		{
			int32 Best = INDEX_NONE;
			float BestW = -1.f;
			for (const FNaniteAssemblyBoneInfluence& I : N.BoneInfluences)
			{
				if (I.BoneWeight > BestW && CS.IsValidIndex(I.BoneIndex)) { BestW = I.BoneWeight; Best = I.BoneIndex; }
			}
			if (Best != INDEX_NONE) { T = T * CS[Best]; ++NBone; }
			else { ++NBad; }
		}
		else
		{
			++NLocal;
		}
		FNaniteAssemblyNode D;
		D.PartIndex = N.PartIndex;
		D.TransformSpace = ENaniteAssemblyNodeTransformSpace::Local;
		D.Transform = FTransform3f(T);
		Dst.Nodes.Add(D);
	}
	Nanite.NaniteAssemblyData = Dst;

	if (!bBase)
	{
		FStaticMeshAttributes A(MD);
		A.Register();
		// keep one polygon group per material so the material list survives an empty base
	}
	NZVeg::Finish(SM, MoveTemp(MD), Nanite);

	const FBox B = SM->GetBoundingBox();
	OutReport = FString::Printf(TEXT("%s: base=%d tris (%s), parts=%d nodes=%d (bone=%d local=%d unresolved=%d) mats=%d bounds min=(%.0f,%.0f,%.0f) max=(%.0f,%.0f,%.0f)"),
		*AssetName, BaseTris, bBase ? TEXT("copied") : TEXT("none"), Dst.Parts.Num(), Dst.Nodes.Num(), NBone, NLocal, NBad, Mats.Num(),
		B.Min.X, B.Min.Y, B.Min.Z, B.Max.X, B.Max.Y, B.Max.Z);
	return SM;
#else
	return nullptr;
#endif
}

UStaticMesh* UNZVegetationLibrary::BuildStaticAssembly(const FString& PackagePath, const FString& AssetName, UStaticMesh* BaseMesh,
	const TArray<UStaticMesh*>& Parts, const TArray<int32>& NodePart, const TArray<FTransform>& NodeTransforms,
	UMaterialInterface* PartMaterialOverride, FString& OutReport)
{
#if WITH_EDITOR
	if (Parts.Num() == 0 || NodePart.Num() != NodeTransforms.Num()) { OutReport = TEXT("bad arguments"); return nullptr; }
	FMeshDescription MD;
	TArray<FStaticMaterial> Mats;
	if (BaseMesh)
	{
		if (const FMeshDescription* BMD = BaseMesh->GetMeshDescription(0)) { MD = *BMD; }
		Mats = BaseMesh->GetStaticMaterials();
	}
	UStaticMesh* SM = NZVeg::NewStaticMeshAsset(PackagePath, AssetName);
	if (!SM) { OutReport = TEXT("cannot create package"); return nullptr; }

	FNaniteAssemblyData Dst;
	for (UStaticMesh* P : Parts)
	{
		FNaniteAssemblyPart Part;
		Part.MeshObjectPath = FSoftObjectPath(P);
		if (P)
		{
			for (const FStaticMaterial& M : P->GetStaticMaterials())
			{
				const int32 Idx = Mats.Num();
				FStaticMaterial NM = M;
				if (PartMaterialOverride) NM.MaterialInterface = PartMaterialOverride;
				NM.MaterialSlotName = FName(*FString::Printf(TEXT("Part%d_%s"), Dst.Parts.Num(), *M.MaterialSlotName.ToString()));
				Mats.Add(NM);
				Part.MaterialRemap.Add(Idx);
			}
		}
		Dst.Parts.Add(Part);
	}
	for (int32 i = 0; i < NodePart.Num(); ++i)
	{
		if (!Parts.IsValidIndex(NodePart[i]) || !Parts[NodePart[i]]) continue;
		FNaniteAssemblyNode N;
		N.PartIndex = NodePart[i];
		N.TransformSpace = ENaniteAssemblyNodeTransformSpace::Local;
		N.Transform = FTransform3f(NodeTransforms[i]);
		Dst.Nodes.Add(N);
	}
	SM->SetStaticMaterials(Mats);
	FMeshNaniteSettings Nanite = BaseMesh ? BaseMesh->GetNaniteSettings() : FMeshNaniteSettings();
	Nanite.NaniteAssemblyData = Dst;
	NZVeg::Finish(SM, MoveTemp(MD), Nanite);
	const FBox B = SM->GetBoundingBox();
	OutReport = FString::Printf(TEXT("%s: parts=%d nodes=%d mats=%d bounds min=(%.0f,%.0f,%.0f) max=(%.0f,%.0f,%.0f)"),
		*AssetName, Dst.Parts.Num(), Dst.Nodes.Num(), Mats.Num(), B.Min.X, B.Min.Y, B.Min.Z, B.Max.X, B.Max.Y, B.Max.Z);
	return SM;
#else
	return nullptr;
#endif
}

FString UNZVegetationLibrary::DescribeMesh(UObject* Mesh)
{
	FString S;
#if WITH_EDITOR
	const FMeshNaniteSettings* NS = nullptr;
	FBox B(ForceInit);
	int32 NMat = 0;
	uint32 NTri = 0, NClu = 0;
	if (UStaticMesh* SM = Cast<UStaticMesh>(Mesh))
	{
		NS = &SM->GetNaniteSettings(); B = SM->GetBoundingBox(); NMat = SM->GetStaticMaterials().Num();
		if (const FStaticMeshRenderData* RD = SM->GetRenderData())
		{
			if (RD->NaniteResourcesPtr.IsValid()) { NTri = RD->NaniteResourcesPtr->NumInputTriangles; NClu = RD->NaniteResourcesPtr->NumClusters; }
		}
	}
	else if (USkeletalMesh* SK = Cast<USkeletalMesh>(Mesh)) { NS = &SK->GetNaniteSettings(); B = SK->GetBounds().GetBox(); NMat = SK->GetMaterials().Num(); }
	if (!NS) return TEXT("not a mesh");
	const FNaniteAssemblyData& A = NS->NaniteAssemblyData;
	int32 NB = 0, NL = 0;
	for (const FNaniteAssemblyNode& N : A.Nodes) { (N.TransformSpace == ENaniteAssemblyNodeTransformSpace::BoneRelative) ? ++NB : ++NL; }
	S = FString::Printf(TEXT("%s nanite=%d nanite_input_tris=%u clusters=%u parts=%d nodes=%d (bone-relative %d, local %d) mats=%d bounds min=(%.0f,%.0f,%.0f) max=(%.0f,%.0f,%.0f)"),
		*Mesh->GetPathName(), NS->bEnabled ? 1 : 0, NTri, NClu, A.Parts.Num(), A.Nodes.Num(), NB, NL, NMat, B.Min.X, B.Min.Y, B.Min.Z, B.Max.X, B.Max.Y, B.Max.Z);
	for (int32 i = 0; i < A.Parts.Num() && i < 40; ++i)
	{
		S += FString::Printf(TEXT("\n  part %d %s remap=%d"), i, *A.Parts[i].MeshObjectPath.ToString(), A.Parts[i].MaterialRemap.Num());
	}
#endif
	return S;
}

bool UNZVegetationLibrary::ConfigureGrassType(ULandscapeGrassType* GrassType, const TArray<FNZGrassVarietySpec>& Varieties)
{
#if WITH_EDITOR
	if (!GrassType) return false;
	GrassType->GrassVarieties.Empty();
	for (const FNZGrassVarietySpec& Sp : Varieties)
	{
		if (!Sp.Mesh) continue;
		FGrassVariety V;
		V.GrassMesh = Sp.Mesh;
		V.GrassDensity.Default = Sp.Density;
		V.GrassDensityQuality.Default = Sp.Density;
		V.bUseGrid = Sp.bUseGrid;
		V.PlacementJitter = Sp.Jitter;
		V.StartCullDistance.Default = Sp.StartCullCm;
		V.StartCullDistanceQuality.Default = Sp.StartCullCm;
		V.EndCullDistance.Default = Sp.EndCullCm;
		V.EndCullDistanceQuality.Default = Sp.EndCullCm;
		V.MinLOD = -1;
		V.AllowedDensityRange = FFloatInterval(Sp.AllowedDensityMin, Sp.AllowedDensityMax);
		V.Scaling = EGrassScaling::LockXY;
		V.ScaleX = FFloatInterval(Sp.MinScaleXY, Sp.MaxScaleXY);
		V.ScaleY = FFloatInterval(Sp.MinScaleXY, Sp.MaxScaleXY);
		V.ScaleZ = FFloatInterval(Sp.MinScaleZ, Sp.MaxScaleZ);
		V.bWeightAttenuatesMaxScale = Sp.bWeightAttenuatesMaxScale;
		V.MaxScaleWeightAttenuation = 0.6f;
		V.RandomRotation = true;
		V.AlignToSurface = Sp.bAlignToSurface;
		V.bUseLandscapeLightmap = false;
		V.bReceivesDecals = false;
		V.bAffectDistanceFieldLighting = false;
		V.bCastDynamicShadow = Sp.bCastShadow;
		V.bCastContactShadow = Sp.bCastShadow;
		GrassType->GrassVarieties.Add(V);
	}
	GrassType->bEnableDensityScaling = true;
	GrassType->MarkPackageDirty();
	GrassType->PostEditChange();
	return GrassType->GrassVarieties.Num() > 0;
#else
	return false;
#endif
}

bool UNZVegetationLibrary::SetGrassOutputs(UMaterialExpressionLandscapeGrassOutput* GrassOutput, const TArray<FName>& Names,
	const TArray<ULandscapeGrassType*>& GrassTypes, const TArray<UMaterialExpression*>& DensityExprs)
{
#if WITH_EDITOR
	if (!GrassOutput) return false;
	GrassOutput->GrassTypes.Empty();
	const int32 N = FMath::Min3(Names.Num(), GrassTypes.Num(), DensityExprs.Num());
	for (int32 i = 0; i < N; ++i)
	{
		if (!GrassTypes[i] || !DensityExprs[i]) continue;
		FGrassInput In(Names[i]);
		In.GrassType = GrassTypes[i];
		In.Input.Connect(0, DensityExprs[i]);
		GrassOutput->GrassTypes.Add(In);
	}
	return GrassOutput->GrassTypes.Num() > 0;
#else
	return false;
#endif
}
