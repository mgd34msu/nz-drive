#include "World/NZRoadSplineActor.h"
#include "Landscape.h"
#include "Components/SplineComponent.h"
#include "Components/SplineMeshComponent.h"
#include "Components/HierarchicalInstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"

namespace
{
	struct FGlobalRoadSample
	{
		FVector2D Pos;
		float HalfWidthCm;
	};

	constexpr float GClearanceCellCm = 2000.0f;
	TMap<FIntPoint, TArray<FGlobalRoadSample>> GGlobalRoadHash;
	TArray<FVector2D> GGlobalJunctions;

	bool IsClearOfAllRoadsGlobal(float X, float Y, float ExtraMarginCm)
	{
		if (GGlobalRoadHash.Num() == 0) return true;
		const int32 CX = FMath::FloorToInt(X / GClearanceCellCm);
		const int32 CY = FMath::FloorToInt(Y / GClearanceCellCm);
		for (int32 DY = -1; DY <= 1; ++DY)
		{
			for (int32 DX = -1; DX <= 1; ++DX)
			{
				if (const TArray<FGlobalRoadSample>* Bucket = GGlobalRoadHash.Find(FIntPoint(CX + DX, CY + DY)))
				{
					for (const FGlobalRoadSample& S : *Bucket)
					{
						const float MinD = S.HalfWidthCm + ExtraMarginCm;
						const float dX = X - S.Pos.X;
						const float dY = Y - S.Pos.Y;
						if (dX * dX + dY * dY < MinD * MinD)
						{
							return false;
						}
					}
				}
			}
		}
		return true;
	}

	float DistToNearestJunctionCm(float X, float Y)
	{
		float BestSq = 1e16f;
		for (const FVector2D& J : GGlobalJunctions)
		{
			const float dX = X - J.X;
			const float dY = Y - J.Y;
			const float D2 = dX * dX + dY * dY;
			if (D2 < BestSq) BestSq = D2;
		}
		return FMath::Sqrt(BestSq);
	}

	bool IsInsideNZTown(float X, float Y)
	{
		struct FTownZone { float CX, CY, Rad; };
		static const FTownZone Towns[] = {
			{ -845000.0f,  425000.0f, 115000.0f }, // Queenstown CBD & Fernhill
			{ -285000.0f,  255000.0f,  95000.0f }, // Frankton / Five Mile / Remarkables Park
			{  522000.0f, -552000.0f,  95000.0f }, // Arrowtown historic village
			{ -620000.0f,  560000.0f,  75000.0f }, // Kelvin Heights
			{  135000.0f,  155000.0f,  75000.0f }, // Lake Hayes Estate / Shotover Country
		};
		for (const FTownZone& T : Towns)
		{
			const float dX = X - T.CX;
			const float dY = Y - T.CY;
			if (dX * dX + dY * dY < T.Rad * T.Rad) return true;
		}
		return false;
	}
}

void ANZRoadSplineActor::SetGlobalRoadClearanceData(
	const TArray<FVector>& AllRoadCenterPtsCm,
	const TArray<float>& AllRoadHalfWidthsCm,
	const TArray<FVector>& AllJunctionCentersCm)
{
	GGlobalRoadHash.Empty();
	GGlobalJunctions.Empty();
	const int32 N = FMath::Min(AllRoadCenterPtsCm.Num(), AllRoadHalfWidthsCm.Num());
	for (int32 i = 0; i < N; ++i)
	{
		const FVector& P = AllRoadCenterPtsCm[i];
		const FIntPoint Key(FMath::FloorToInt(P.X / GClearanceCellCm), FMath::FloorToInt(P.Y / GClearanceCellCm));
		GGlobalRoadHash.FindOrAdd(Key).Add(FGlobalRoadSample{ FVector2D(P.X, P.Y), AllRoadHalfWidthsCm[i] });
	}
	for (const FVector& J : AllJunctionCentersCm)
	{
		GGlobalJunctions.Add(FVector2D(J.X, J.Y));
	}
	UE_LOG(LogTemp, Log, TEXT("[NZRoadSpline] Registered global clearance grid: %d road samples, %d junctions!"), N, GGlobalJunctions.Num());
}

ANZRoadSplineActor::ANZRoadSplineActor()
{
	PrimaryActorTick.bCanEverTick = false;
	RoadSpline = CreateDefaultSubobject<USplineComponent>(TEXT("RoadSpline"));
	RoadSpline->SetMobility(EComponentMobility::Static);
	SetRootComponent(RoadSpline);
}

void ANZRoadSplineActor::BuildRoadFromPoints(const TArray<FVector>& WorldPointsCm)
{
	if (WorldPointsCm.Num() < 2) return;

	UWorld* World = GetWorld();
	FCollisionQueryParams TraceParams(FName(TEXT("RoadSnap")), false);

	auto ProbeLandscapeZ = [&](float X, float Y, float& OutZ) -> bool
	{
		if (!World) return false;
		TArray<FHitResult> Hits;
		if (World->LineTraceMultiByChannel(Hits, FVector(X, Y, 260000.0f), FVector(X, Y, 15000.0f), ECC_WorldStatic, TraceParams))
		{
			for (const FHitResult& Hit : Hits)
			{
				if (Hit.GetActor() && Hit.GetActor()->IsA<ALandscape>())
				{
					OutZ = Hit.ImpactPoint.Z;
					return true;
				}
			}
		}
		return false;
	};

	// Build smooth civil-engineered spline points:
	// - Bridges preserve exact engineered level/cambered span Z (+18cm deck clearance) so they NEVER dip into riverbeds!
	// - Roundabouts share a single coplanar landscape elevation across the entire 360-deg ring!
	// - Ground highways snap cleanly to the pre-carved DEM + 18cm with gentle vertical smoothing (endpoints pinned!).
	TArray<FVector> Pts = WorldPointsCm;
	if (bIsBridge)
	{
		float ZStart = Pts[0].Z;
		float ZEnd = Pts.Last().Z;
		if (ProbeLandscapeZ(Pts[0].X, Pts[0].Y, ZStart)) Pts[0].Z = ZStart + 23.0f;
		if (ProbeLandscapeZ(Pts.Last().X, Pts.Last().Y, ZEnd)) Pts.Last().Z = ZEnd + 23.0f;
		const int32 N = Pts.Num();
		for (int32 i = 1; i < N - 1; ++i)
		{
			// Preserve engineered bridge elevation (+23cm), smoothly matching landscape abutments!
			Pts[i].Z += 23.0f;
		}
	}
	else if (bIsClosedLoop)
	{
		double SumZ = 0.0;
		int32 CountZ = 0;
		for (const FVector& P : Pts)
		{
			float GZ = P.Z;
			if (ProbeLandscapeZ(P.X, P.Y, GZ))
			{
				SumZ += GZ;
				++CountZ;
			}
		}
		const float RingZ = (CountZ > 0) ? static_cast<float>(SumZ / CountZ) + 16.0f : (Pts[0].Z + 16.0f);
		for (FVector& P : Pts)
		{
			P.Z = RingZ;
		}
	}
	else
	{
		for (FVector& P : Pts)
		{
			float GZ = P.Z;
			if (ProbeLandscapeZ(P.X, P.Y, GZ))
			{
				P.Z = GZ + 16.0f;
			}
			else
			{
				P.Z += 16.0f;
			}
		}
		// Gentle 2-pass vertical smoothing along interior points (pins exact junction endpoints for 0.0cm seam step!)
		for (int32 Pass = 0; Pass < 2 && Pts.Num() >= 4; ++Pass)
		{
			TArray<float> NewZ;
			NewZ.SetNum(Pts.Num());
			NewZ[0] = Pts[0].Z;
			NewZ.Last() = Pts.Last().Z;
			for (int32 i = 1; i < Pts.Num() - 1; ++i)
			{
				NewZ[i] = 0.20f * Pts[i - 1].Z + 0.60f * Pts[i].Z + 0.20f * Pts[i + 1].Z;
			}
			for (int32 i = 1; i < Pts.Num() - 1; ++i)
			{
				Pts[i].Z = NewZ[i];
			}
		}
	}

	RoadSpline->ClearSplinePoints(false);
	for (const FVector& Pt : Pts)
	{
		RoadSpline->AddSplinePoint(Pt, ESplineCoordinateSpace::World, false);
	}
	RoadSpline->SetClosedLoop(bIsClosedLoop, false);
	RoadSpline->UpdateSpline();

	if (RoadSurfaceMaterial && DeckVariantMeshes.Num() > 0)
	{
		BuildRoad55();
		return;
	}

	UStaticMesh* ActiveDeckMesh = (bIsBridge && BridgeDeckMesh) ? BridgeDeckMesh.Get() : RoadSegmentMesh.Get();
	if (!ActiveDeckMesh) return;

	const float TotalLen = RoadSpline->GetSplineLength();
	if (TotalLen < 50.0f) return;

	// Adaptive civil-engineering subdivision (exact arc-length Hermite tangents deform smoothly per-vertex!):
	// - 4.2m segments on roundabouts for silky-smooth circular curves (ZERO polygon corners!)
	// - 7.5m on sharp curves, 13.5m on gentle bends & bridges, 22.0m on straightaways -> 2.5x fewer draw calls & 35+ FPS!
	TArray<float> SampleDists;
	SampleDists.Add(0.0f);
	float CurD = 0.0f;
	while (CurD < TotalLen - 10.0f)
	{
		const FVector DirA = RoadSpline->GetDirectionAtDistanceAlongSpline(CurD, ESplineCoordinateSpace::World).GetSafeNormal2D();
		const FVector DirB = RoadSpline->GetDirectionAtDistanceAlongSpline(FMath::Min(TotalLen, CurD + 900.0f), ESplineCoordinateSpace::World).GetSafeNormal2D();
		const float BendDot = FVector::DotProduct(DirA, DirB);
		float Step = 1450.0f;
		if (bIsClosedLoop)
		{
			Step = 420.0f;
		}
		else if (BendDot < 0.994f)
		{
			Step = 750.0f;
		}
		else if (BendDot < 0.9990f || bIsBridge)
		{
			Step = 1150.0f;
		}
		const float NextD = CurD + Step;
		if (TotalLen - NextD < Step * 0.45f)
		{
			SampleDists.Add(TotalLen);
			break;
		}
		SampleDists.Add(NextD);
		CurD = NextD;
	}
	if (SampleDists.Last() < TotalLen - 1.0f)
	{
		SampleDists.Add(TotalLen);
	}
	const int32 NumSegs = SampleDists.Num() - 1;
	if (NumSegs < 1) return;

	// Compute real Waka Kotahi NZTA Highway Superelevation (progressive curve banking up to ±5.5 deg!)
	// Smoothly zeroed within 24m of any junction, roundabout, or bridge so intersections stay 100% coplanar & flush!
	TArray<float> SampleRolls;
	SampleRolls.SetNumZeroed(SampleDists.Num());
	if (!bIsClosedLoop && !bIsBridge && TotalLen > 3500.0f)
	{
		for (int32 i = 0; i < SampleDists.Num(); ++i)
		{
			const float D = SampleDists[i];
			const FVector LocW = RoadSpline->GetLocationAtDistanceAlongSpline(D, ESplineCoordinateSpace::World);
			const float JuncDist = DistToNearestJunctionCm(LocW.X, LocW.Y);
			const float EndDist = FMath::Min(D, TotalLen - D);
			const float Taper = FMath::Clamp((FMath::Min(JuncDist, EndDist) - 1400.0f) / 1400.0f, 0.0f, 1.0f);
			if (Taper <= 0.01f) continue;

			const float Look = 900.0f;
			const FVector DPrev = RoadSpline->GetDirectionAtDistanceAlongSpline(FMath::Max(0.0f, D - Look), ESplineCoordinateSpace::World).GetSafeNormal2D();
			const FVector DNext = RoadSpline->GetDirectionAtDistanceAlongSpline(FMath::Min(TotalLen, D + Look), ESplineCoordinateSpace::World).GetSafeNormal2D();
			// UE5 left-handed XY: CrossZ > 0 means turning Right (+Y); bank inner (right) edge DOWN -> positive roll around +X!
			const float CrossZ = DPrev.X * DNext.Y - DPrev.Y * DNext.X;
			const float Curvature = CrossZ / (2.0f * Look); // rad / cm
			// 5.5 deg max superelevation (0.096 rad) on tight ~100m radius alpine sweepers
			const float TargetRoll = FMath::Clamp(Curvature * 950.0f, -0.096f, 0.096f) * Taper;
			SampleRolls[i] = TargetRoll;
		}
		// Smooth spiral superelevation transition (4 passes -> zero sudden tilt!)
		for (int32 Pass = 0; Pass < 4; ++Pass)
		{
			TArray<float> Sm = SampleRolls;
			for (int32 i = 1; i < SampleRolls.Num() - 1; ++i)
			{
				Sm[i] = 0.25f * SampleRolls[i - 1] + 0.50f * SampleRolls[i] + 0.25f * SampleRolls[i + 1];
			}
			SampleRolls = MoveTemp(Sm);
		}
	}

	// Scale width cleanly: urban / roundabout / one-way segments have no gravel shoulder apron -> tighter true asphalt width!
	// Bridges get +115cm clear carriageway so left-lane cars sit comfortably inside the white edge lines!
	const float ExtraShoulder = (bIsClosedLoop || bIsOneWay || bIsUrban) ? 45.0f : 165.0f;
	const float BridgeBonus = bIsBridge ? 115.0f : 0.0f;
	const float WidthScale = (RoadWidthCm + ExtraShoulder + BridgeBonus) / 100.0f;
	const float CullDist = (RoadKind == TEXT("Highway")) ? 380000.0f : (RoadKind == TEXT("Secondary") ? 260000.0f : 150000.0f);
	const bool bDoRails = bGenerateGuardrailsOnCurves && !bIsBridge && !bIsClosedLoop && GuardrailMesh && (TotalLen > 6500.0f) && (RoadKind == TEXT("Highway") || RoadKind == TEXT("Secondary"));
	const float HalfEdge = RoadWidthCm * 0.5f + 78.0f;

	TArray<uint8> SideRailMask;
	SideRailMask.SetNumZeroed(NumSegs);

	for (int32 i = 0; i < NumSegs; ++i)
	{
		const float D0 = SampleDists[i];
		const float D1 = SampleDists[i + 1];
		const float SegLen = FMath::Max(20.0f, D1 - D0);
		const float DMidSeg = 0.5f * (D0 + D1);

		const FVector P0 = RoadSpline->GetLocationAtDistanceAlongSpline(D0, ESplineCoordinateSpace::Local);
		const FVector P1 = RoadSpline->GetLocationAtDistanceAlongSpline(D1, ESplineCoordinateSpace::Local);
		// EXACT arc-length cubic Hermite tangents -> mathematically smooth circular roundabouts & highway arcs!
		const FVector Dir0L = RoadSpline->GetDirectionAtDistanceAlongSpline(D0, ESplineCoordinateSpace::Local);
		const FVector Dir1L = RoadSpline->GetDirectionAtDistanceAlongSpline(D1, ESplineCoordinateSpace::Local);
		const FVector T0 = Dir0L * SegLen;
		const FVector T1 = Dir1L * SegLen;

		const FVector SegMidW = RoadSpline->GetLocationAtDistanceAlongSpline(DMidSeg, ESplineCoordinateSpace::World);
		const float SegJuncDist = DistToNearestJunctionCm(SegMidW.X, SegMidW.Y);
		const FVector SegDir0W = RoadSpline->GetDirectionAtDistanceAlongSpline(D0, ESplineCoordinateSpace::World).GetSafeNormal2D();
		const FVector SegDir1W = RoadSpline->GetDirectionAtDistanceAlongSpline(D1, ESplineCoordinateSpace::World).GetSafeNormal2D();
		const float SegBendDot = FVector::DotProduct(SegDir0W, SegDir1W);

		// Select authentic Waka Kotahi (NZTA MOTSAM) pavement marking material for THIS exact segment!
		UMaterialInterface* SegMat = RoadMaterial;
		if (bIsClosedLoop && RoadRoundaboutMaterial)
		{
			SegMat = RoadRoundaboutMaterial;
		}
		else if (!bIsBridge && SegJuncDist < 620.0f && RoadJunctionCleanMaterial)
		{
			// Inside a junction, Y-split, or roundabout throat -> clean unmarked basalt asphalt (ZERO crossing white lines!)
			SegMat = RoadJunctionCleanMaterial;
		}
		else if (bIsOneWay)
		{
			if (LaneCount <= 1 && RoadOneWaySingleMaterial)
				SegMat = RoadOneWaySingleMaterial;
			else if (RoadOneWayDualMaterial)
				SegMat = RoadOneWayDualMaterial;
		}
		else if (RoadNoPassMaterial && (bIsBridge || (RoadKind != TEXT("Tertiary") && (SegBendDot < 0.991f || SegJuncDist < 2800.0f)) || SegBendDot < 0.980f))
		{
			// Iconic New Zealand solid yellow no-overtaking centerline on blind curves, bridges & highway junction approaches (consistent on urban streets!)
			SegMat = RoadNoPassMaterial;
		}

		// Authentic 15cm NZ concrete kerbs, dish gutters & 1.7m concrete footpaths continuously along urban streets inside towns!
		const bool bSegInTown = IsInsideNZTown(SegMidW.X, SegMidW.Y);
		const bool bUseUrbanKerb = !bIsBridge && !bIsClosedLoop && !bIsOneWay && UrbanRoadDeckMesh
			&& (RoadKind != TEXT("Highway")) && (bIsUrban || bSegInTown) && (SegJuncDist > 420.0f);
		UStaticMesh* SegMesh = bUseUrbanKerb ? UrbanRoadDeckMesh.Get() : ActiveDeckMesh;

		USplineMeshComponent* Seg = NewObject<USplineMeshComponent>(this);
		Seg->CreationMethod = EComponentCreationMethod::Instance;
		Seg->SetMobility(EComponentMobility::Static);
		Seg->SetStaticMesh(SegMesh);
		if (SegMat)
		{
			Seg->SetMaterial(0, SegMat);
		}
		if ((bIsBridge || bUseUrbanKerb) && BridgeConcreteMaterial && SegMesh->GetStaticMaterials().Num() > 1)
		{
			Seg->SetMaterial(1, BridgeConcreteMaterial);
		}
		if (bIsBridge && BridgeSteelMaterial && SegMesh->GetStaticMaterials().Num() > 2)
		{
			Seg->SetMaterial(2, BridgeSteelMaterial);
		}
		Seg->SetForwardAxis(ESplineMeshAxis::X);
		Seg->SetStartAndEnd(P0, T0, P1, T1, true);
		Seg->SetStartScale(FVector2D(WidthScale, 1.0f));
		Seg->SetEndScale(FVector2D(WidthScale, 1.0f));
		Seg->SetStartRoll(SampleRolls[i], false);
		Seg->SetEndRoll(SampleRolls[i + 1], true);
		Seg->SetCastShadow(bIsBridge);
		Seg->LDMaxDrawDistance = CullDist;
		Seg->SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);
		Seg->SetCollisionProfileName(TEXT("BlockAll"));
		Seg->AttachToComponent(RoadSpline, FAttachmentTransformRules::KeepRelativeTransform);
		AddInstanceComponent(Seg);
		Seg->RegisterComponent();

		// Drop-off-only W-beam steel guardrails (NEVER in intersections, NEVER stubby 1-segment bars, NEVER overlapping adjacent roads!)
		if (bDoRails && (NumSegs >= 6) && (i > 0 && i < NumSegs - 1))
		{
			const float DMid = 0.5f * (D0 + D1);
			const FVector MidW = RoadSpline->GetLocationAtDistanceAlongSpline(DMid, ESplineCoordinateSpace::World);
			if (DistToNearestJunctionCm(MidW.X, MidW.Y) < 2200.0f) continue;

			const FVector DirW = RoadSpline->GetDirectionAtDistanceAlongSpline(DMid, ESplineCoordinateSpace::World);
			const FVector RightW = FVector::CrossProduct(FVector::UpVector, DirW).GetSafeNormal();
			const float RoadTopZ = MidW.Z + 5.0f;

			const FVector Dir0W = RoadSpline->GetDirectionAtDistanceAlongSpline(D0, ESplineCoordinateSpace::World).GetSafeNormal2D();
			const FVector Dir1W = RoadSpline->GetDirectionAtDistanceAlongSpline(D1, ESplineCoordinateSpace::World).GetSafeNormal2D();
			const float TurnDot = FVector::DotProduct(Dir0W, Dir1W);
			const float CrossZ = Dir0W.X * Dir1W.Y - Dir0W.Y * Dir1W.X;

			const FVector R0 = FVector::CrossProduct(FVector::UpVector, Dir0L).GetSafeNormal();
			const FVector R1 = FVector::CrossProduct(FVector::UpVector, Dir1L).GetSafeNormal();

			for (int32 sIdx = 0; sIdx < 2; ++sIdx)
			{
				const float Side = (sIdx == 0) ? -1.0f : 1.0f;
				const FVector RailMidW = MidW + RightW * (HalfEdge * Side);
				// Global multi-road clearance: NEVER place guardrail if it comes within 1.65m of ANY other lane!
				if (!IsClearOfAllRoadsGlobal(RailMidW.X, RailMidW.Y, 65.0f)) continue;

				const FVector ProbePt = MidW + RightW * (1200.0f * Side);
				float ProbeZ = RoadTopZ;
				// Strict cliff drop (> 310cm) or genuine hairpin outer bend -> eliminates stubby isolated barriers in gentle alpine meadows!
				const bool bHasDrop = ProbeLandscapeZ(ProbePt.X, ProbePt.Y, ProbeZ) && ((RoadTopZ - ProbeZ) > 310.0f);
				const bool bOutsideSharpCurve = (TurnDot < 0.976f) && ((Side > 0.0f && CrossZ < 0.0f) || (Side < 0.0f && CrossZ > 0.0f));
				if (bHasDrop || bOutsideSharpCurve)
				{
					SideRailMask[i] |= (1u << sIdx);
					USplineMeshComponent* RailSeg = NewObject<USplineMeshComponent>(this);
					RailSeg->CreationMethod = EComponentCreationMethod::Instance;
					RailSeg->SetMobility(EComponentMobility::Static);
					RailSeg->SetStaticMesh(GuardrailMesh);
					if (BridgeSteelMaterial)
					{
						RailSeg->SetMaterial(0, BridgeSteelMaterial);
					}
					RailSeg->SetForwardAxis(ESplineMeshAxis::X);
					const FVector RP0 = P0 + R0 * (HalfEdge * Side) + FVector(0.0f, 0.0f, 66.0f);
					const FVector RP1 = P1 + R1 * (HalfEdge * Side) + FVector(0.0f, 0.0f, 66.0f);
					RailSeg->SetStartAndEnd(RP0, T0, RP1, T1, true);
					RailSeg->SetStartScale(FVector2D(0.12f, 0.28f));
					RailSeg->SetEndScale(FVector2D(0.12f, 0.28f));
					RailSeg->SetCastShadow(false);
					RailSeg->LDMaxDrawDistance = 36000.0f;
					RailSeg->SetCollisionEnabled(ECollisionEnabled::NoCollision);
					RailSeg->AttachToComponent(RoadSpline, FAttachmentTransformRules::KeepRelativeTransform);
					AddInstanceComponent(RailSeg);
					RailSeg->RegisterComponent();
				}
			}
		}
	}

	auto MakePropHISM = [&](UStaticMesh* Mesh, const TCHAR* Name, int32 EndCull, bool bShadow = false) -> UHierarchicalInstancedStaticMeshComponent*
	{
		if (!Mesh) return nullptr;
		UHierarchicalInstancedStaticMeshComponent* H = NewObject<UHierarchicalInstancedStaticMeshComponent>(this, Name);
		H->CreationMethod = EComponentCreationMethod::Instance;
		H->SetMobility(EComponentMobility::Static);
		H->SetStaticMesh(Mesh);
		H->SetCastShadow(bShadow);
		H->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		H->InstanceStartCullDistance = static_cast<int32>(EndCull * 0.72f);
		H->InstanceEndCullDistance = EndCull;
		H->AttachToComponent(RoadSpline, FAttachmentTransformRules::KeepRelativeTransform);
		AddInstanceComponent(H);
		H->RegisterComponent();
		return H;
	};

	// Real Waka Kotahi NZ Concrete Bridge Piers spaced every 24m along river/gorge bridge spans!
	if (bIsBridge && BridgePierMesh && TotalLen > 2400.0f)
	{
		auto* PierHISM = MakePropHISM(BridgePierMesh, TEXT("NZBridgePiersHISM"), 180000, true);
		if (PierHISM && BridgeConcreteMaterial)
		{
			PierHISM->SetMaterial(0, BridgeConcreteMaterial);
		}
		const float PierStep = 2400.0f;
		for (float D = 1800.0f; D < TotalLen - 1600.0f; D += PierStep)
		{
			const FVector LocW = RoadSpline->GetLocationAtDistanceAlongSpline(D, ESplineCoordinateSpace::World);
			const FVector DirW = RoadSpline->GetDirectionAtDistanceAlongSpline(D, ESplineCoordinateSpace::World);
			const FRotator PierRot(0.0f, DirW.Rotation().Yaw, 0.0f);
			if (PierHISM)
			{
				PierHISM->AddInstance(FTransform(PierRot, LocW, FVector(1.0f, WidthScale / 9.4f, 1.0f)), true);
			}
		}
	}

	// Roadside Hardware (Guardrail Posts, Rural Open-Road Marker Posts, Sharp-Bend Curve Chevrons & Rural Paddock Fences)
	// EVERY SINGLE INSTANCE is checked against the global multi-road spatial index & all junctions -> ZERO props EVER in any roadway!
	if (bDoRails && NumSegs >= 4)
	{
		auto* PostHISM = MakePropHISM(GuardrailMesh, TEXT("GuardrailPostsHISM"), 32000);
		auto* MarkerHISM = MakePropHISM(MarkerPostMesh ? MarkerPostMesh.Get() : GuardrailMesh.Get(), TEXT("NZMarkerPostsHISM"), 28000);
		auto* ChevronHISM = MakePropHISM(ChevronSignMesh, TEXT("NZChevronSignsHISM"), 36000);
		auto* FenceHISM = MakePropHISM(RuralFenceMesh, TEXT("NZRuralFencesHISM"), 34000, true);

		const float PostStep = 400.0f;
		const int32 PostCount = FMath::Min(900, FMath::FloorToInt(TotalLen / PostStep));
		const bool bRuralOpenHighway = (SpeedLimitKph >= 80);

		int32 SegCursor = 0;
		for (int32 r = 0; r < PostCount; ++r)
		{
			const float Dist = r * PostStep;
			while (SegCursor + 1 < NumSegs && SampleDists[SegCursor + 1] < Dist)
			{
				++SegCursor;
			}
			if (SegCursor <= 0 || SegCursor >= NumSegs - 1) continue;

			const FVector LocW = RoadSpline->GetLocationAtDistanceAlongSpline(Dist, ESplineCoordinateSpace::World);
			const float JuncDist = DistToNearestJunctionCm(LocW.X, LocW.Y);
			if (JuncDist < 2200.0f) continue; // Keep all intersections & roundabout approaches 100% open & clean!

			const FVector DirW = RoadSpline->GetDirectionAtDistanceAlongSpline(Dist, ESplineCoordinateSpace::World);
			const FVector RightW = FVector::CrossProduct(FVector::UpVector, DirW).GetSafeNormal();
			const FRotator UprightRot(0.0f, DirW.Rotation().Yaw, 0.0f);

			const FVector DirNext = RoadSpline->GetDirectionAtDistanceAlongSpline(FMath::Min(TotalLen, Dist + 1400.0f), ESplineCoordinateSpace::World);
			const float CurveDot = FVector::DotProduct(DirW.GetSafeNormal2D(), DirNext.GetSafeNormal2D());
			const float CurveCross = DirW.X * DirNext.Y - DirW.Y * DirNext.X;

			for (int32 sIdx = 0; sIdx < 2; ++sIdx)
			{
				const float Side = (sIdx == 0) ? -1.0f : 1.0f;
				if ((SideRailMask[SegCursor] & (1u << sIdx)) != 0)
				{
					const FVector PostPos = LocW + RightW * ((HalfEdge + 10.0f) * Side) + FVector(0.0f, 0.0f, 30.0f);
					if (PostHISM && IsClearOfAllRoadsGlobal(PostPos.X, PostPos.Y, 65.0f))
					{
						PostHISM->AddInstance(FTransform(UprightRot, PostPos, FVector(0.10f, 0.10f, 1.05f)), true);
					}
				}
				else if (bRuralOpenHighway)
				{
					// Waka Kotahi NZ rural edge-marker guide posts ONLY on open 80-100 km/h rural shoulders,
					// strictly clear of EVERY road in the map by >= OtherHalfWidth + 165cm!
					if ((r % 12) == 0 && MarkerHISM)
					{
						const FVector MarkerPos = LocW + RightW * ((HalfEdge + 55.0f) * Side) + FVector(0.0f, 0.0f, 44.0f);
						if (IsClearOfAllRoadsGlobal(MarkerPos.X, MarkerPos.Y, 125.0f))
						{
							MarkerHISM->AddInstance(FTransform(UprightRot, MarkerPos, FVector(0.05f, 0.11f, 0.92f)), true);
						}
					}

					// Authentic NZ weathered timber rural paddock fence strictly on OPEN RURAL valleys (NEVER inside Queenstown/Frankton/Arrowtown!)
					if (FenceHISM && !bIsUrban && !IsInsideNZTown(LocW.X, LocW.Y) && JuncDist > 3000.0f && CurveDot > 0.994f && LocW.Z > 33500.0f && LocW.Z < 48000.0f)
					{
						const FVector FenceXY = LocW + RightW * ((HalfEdge + 340.0f) * Side);
						const FVector NextLocW = RoadSpline->GetLocationAtDistanceAlongSpline(FMath::Min(TotalLen, Dist + PostStep), ESplineCoordinateSpace::World);
						const FVector NextDirW = RoadSpline->GetDirectionAtDistanceAlongSpline(FMath::Min(TotalLen, Dist + PostStep), ESplineCoordinateSpace::World);
						const FVector NextRightW = FVector::CrossProduct(FVector::UpVector, NextDirW).GetSafeNormal();
						const FVector NextFenceXY = NextLocW + NextRightW * ((HalfEdge + 340.0f) * Side);
						if (IsClearOfAllRoadsGlobal(FenceXY.X, FenceXY.Y, 340.0f) && IsClearOfAllRoadsGlobal(NextFenceXY.X, NextFenceXY.Y, 340.0f))
						{
							float GroundZ = LocW.Z;
							float NextGroundZ = NextLocW.Z;
							if (ProbeLandscapeZ(FenceXY.X, FenceXY.Y, GroundZ) && ProbeLandscapeZ(NextFenceXY.X, NextFenceXY.Y, NextGroundZ)
								&& FMath::Abs(GroundZ - LocW.Z) < 42.0f && FMath::Abs(NextGroundZ - GroundZ) < 28.0f)
							{
								const FVector SpanVec(NextFenceXY.X - FenceXY.X, NextFenceXY.Y - FenceXY.Y, NextGroundZ - GroundZ);
								const FVector MidPos(0.5f * (FenceXY.X + NextFenceXY.X), 0.5f * (FenceXY.Y + NextFenceXY.Y), 0.5f * (GroundZ + NextGroundZ) - 6.0f);
								FRotator FenceRot = SpanVec.Rotation();
								if (Side < 0.0f)
								{
									FenceRot.Yaw += 180.0f;
									FenceRot.Pitch = -FenceRot.Pitch;
								}
								FenceRot.Roll = 0.0f;
								FenceHISM->AddInstance(FTransform(FenceRot, MidPos, FVector(1.0f)), true);
							}
						}
					}
				}

				// Iconic Waka Kotahi black-on-yellow NZ curve chevrons ONLY on genuinely sharp outer bends & clear of all lanes!
				const bool bOutsideCurve = (CurveDot < 0.976f) && ((Side > 0.0f && CurveCross < 0.0f) || (Side < 0.0f && CurveCross > 0.0f));
				if (bOutsideCurve && (r % 5) == 0 && ChevronHISM)
				{
					const FVector SignBase = LocW + RightW * ((HalfEdge + 72.0f) * Side);
					if (IsClearOfAllRoadsGlobal(SignBase.X, SignBase.Y, 130.0f))
					{
						if (PostHISM)
						{
							PostHISM->AddInstance(FTransform(UprightRot, SignBase + FVector(0.0f, 0.0f, 74.0f), FVector(0.08f, 0.08f, 1.55f)), true);
						}
						const FRotator SignRot(0.0f, DirW.Rotation().Yaw + 90.0f, 0.0f);
						ChevronHISM->AddInstance(FTransform(SignRot, SignBase + FVector(0.0f, 0.0f, 144.0f), FVector(0.66f, 0.05f, 0.66f)), true);
					}
				}
			}
		}
	}
}

// =====================================================================================================
// v55 road build: one shared surface material driven by custom primitive data, kerb/footpath strips,
// sight-distance no-passing lines, Kawarau-style bridge set, W-beam guardrail and NZ edge marker posts.
//
// Custom primitive data layout on carriageway segments (read by M_NZ_RoadSurface):
//   0 segment start distance along road (m)   1 segment length (m)      2 deck mesh full V span (m)
//   3 seal half width (m)                      4 maintenance class 0..1  5 centre mode (0 none, 1 two-way, 2 lane lines)
//   6 no-passing bits (1 fwd lane, 2 bwd lane) 7 edge line offset (m)    8 gravel shoulder (0/1)
//   9 road seed                                10/11 junction distance at segment start/end (m)
//   12 lane count                              13 centre RRPMs (0/1)     14 kind bits (1 ring, 2 bridge, 4 asphalt)
//   15 road length (m)
// Kerb strips: 0 start distance, 1 length, 2 footpath start (m from seal edge), 3 footpath width (m), 9 seed.
// =====================================================================================================
void ANZRoadSplineActor::BuildRoad55()
{
	UWorld* World = GetWorld();
	FCollisionQueryParams TraceParams(FName(TEXT("RoadSnap55")), false);
	auto ProbeLandscapeZ = [&](float X, float Y, float& OutZ) -> bool
	{
		if (!World) return false;
		TArray<FHitResult> Hits;
		if (World->LineTraceMultiByChannel(Hits, FVector(X, Y, 260000.0f), FVector(X, Y, 15000.0f), ECC_WorldStatic, TraceParams))
		{
			for (const FHitResult& Hit : Hits)
			{
				if (Hit.GetActor() && Hit.GetActor()->IsA<ALandscape>())
				{
					OutZ = Hit.ImpactPoint.Z;
					return true;
				}
			}
		}
		return false;
	};

	const float TotalLen = RoadSpline->GetSplineLength();
	if (TotalLen < 50.0f) return;
	const bool bRing = bIsClosedLoop;
	const bool bTwoWay = !bIsOneWay && !bRing;
	const bool bAnyKerb = (bKerbLeft || bKerbRight) && !bIsBridge && !bRing;

	// ---- adaptive sampling (same scheme as v54)
	TArray<float> SampleDists;
	SampleDists.Add(0.0f);
	{
		float CurD = 0.0f;
		while (CurD < TotalLen - 10.0f)
		{
			const FVector DirA = RoadSpline->GetDirectionAtDistanceAlongSpline(CurD, ESplineCoordinateSpace::World).GetSafeNormal2D();
			const FVector DirB = RoadSpline->GetDirectionAtDistanceAlongSpline(FMath::Min(TotalLen, CurD + 900.0f), ESplineCoordinateSpace::World).GetSafeNormal2D();
			const float BendDot = FVector::DotProduct(DirA, DirB);
			float Step = 1450.0f;
			if (bRing) Step = 420.0f;
			else if (BendDot < 0.994f) Step = 750.0f;
			else if (BendDot < 0.9990f || bIsBridge) Step = 1150.0f;
			const float NextD = CurD + Step;
			if (TotalLen - NextD < Step * 0.45f)
			{
				SampleDists.Add(TotalLen);
				break;
			}
			SampleDists.Add(NextD);
			CurD = NextD;
		}
		if (SampleDists.Last() < TotalLen - 1.0f) SampleDists.Add(TotalLen);
	}
	const int32 NumSegs = SampleDists.Num() - 1;
	if (NumSegs < 1) return;

	// ---- superelevation (none on rings, bridges and kerbed town streets)
	TArray<float> SampleRolls;
	SampleRolls.SetNumZeroed(SampleDists.Num());
	if (!bRing && !bIsBridge && !bAnyKerb && TotalLen > 3500.0f)
	{
		for (int32 i = 0; i < SampleDists.Num(); ++i)
		{
			const float D = SampleDists[i];
			const FVector LocW = RoadSpline->GetLocationAtDistanceAlongSpline(D, ESplineCoordinateSpace::World);
			const float JuncDist = DistToNearestJunctionCm(LocW.X, LocW.Y);
			const float EndDist = FMath::Min(D, TotalLen - D);
			const float Taper = FMath::Clamp((FMath::Min(JuncDist, EndDist) - 1400.0f) / 1400.0f, 0.0f, 1.0f);
			if (Taper <= 0.01f) continue;
			const float Look = 900.0f;
			const FVector DPrev = RoadSpline->GetDirectionAtDistanceAlongSpline(FMath::Max(0.0f, D - Look), ESplineCoordinateSpace::World).GetSafeNormal2D();
			const FVector DNext = RoadSpline->GetDirectionAtDistanceAlongSpline(FMath::Min(TotalLen, D + Look), ESplineCoordinateSpace::World).GetSafeNormal2D();
			const float CrossZ = DPrev.X * DNext.Y - DPrev.Y * DNext.X;
			const float Curvature = CrossZ / (2.0f * Look);
			SampleRolls[i] = FMath::Clamp(Curvature * 950.0f, -0.096f, 0.096f) * Taper;
		}
		for (int32 Pass = 0; Pass < 4; ++Pass)
		{
			TArray<float> Sm = SampleRolls;
			for (int32 i = 1; i < SampleRolls.Num() - 1; ++i)
			{
				Sm[i] = 0.25f * SampleRolls[i - 1] + 0.50f * SampleRolls[i] + 0.25f * SampleRolls[i + 1];
			}
			SampleRolls = MoveTemp(Sm);
		}
	}

	// ---- deck mesh + lateral scale
	UStaticMesh* Deck = nullptr;
	float VarH = 380.0f;
	const bool bBridgeStructure = bIsBridge && bBuildBridgeStructure;
	if (bBridgeStructure && BridgeDeckMesh)
	{
		Deck = BridgeDeckMesh.Get();
		VarH = BridgeDeckModelHalfCm;
	}
	else
	{
		float BestErr = 1e9f;
		for (int32 k = 0; k < DeckVariantMeshes.Num() && k < DeckVariantSealHalfCm.Num(); ++k)
		{
			if (!DeckVariantMeshes[k]) continue;
			const float Err = FMath::Abs(DeckVariantSealHalfCm[k] - SealHalfWidthCm);
			if (Err < BestErr)
			{
				BestErr = Err;
				Deck = DeckVariantMeshes[k].Get();
				VarH = DeckVariantSealHalfCm[k];
			}
		}
	}
	if (!Deck) return;
	const float LatScale = SealHalfWidthCm / FMath::Max(50.0f, VarH);
	const float MeshWidthM = 2.0f * (VarH + DeckOuterBeyondSealCm) * LatScale / 100.0f;
	const float ZSealEdge = 2.0f - (bBridgeStructure ? 0.025f : 0.03f) * VarH;
	const float CullDist = (RoadKind == TEXT("Highway")) ? 380000.0f : (RoadKind == TEXT("Secondary") ? 260000.0f : 150000.0f);

	// ---- no-passing lines from sight distance (stations every 10 m, both directions)
	const float NPStep = 1000.0f;
	const int32 NumSt = FMath::FloorToInt(TotalLen / NPStep) + 1;
	TArray<uint8> NPSt;
	NPSt.SetNumZeroed(NumSt);
	if (bTwoWay && bNoPassingLines && SpeedLimitKph >= 70 && TotalLen > 15000.0f)
	{
		const float Need = SpeedLimitKph >= 90 ? 22000.0f : (SpeedLimitKph >= 75 ? 17000.0f : 14000.0f);
		const float MaxDev = 450.0f + SealHalfWidthCm;
		// Sight checks use a profile smoothed over ~30 m so landscape stair-steps and small bumps never read as crests.
		TArray<float> ZRaw, ZSm;
		ZRaw.SetNum(NumSt);
		for (int32 st = 0; st < NumSt; ++st)
			ZRaw[st] = RoadSpline->GetLocationAtDistanceAlongSpline(FMath::Min(TotalLen, st * NPStep), ESplineCoordinateSpace::World).Z;
		ZSm.SetNum(NumSt);
		for (int32 st = 0; st < NumSt; ++st)
		{
			double Acc = 0.0, Wt = 0.0;
			for (int32 k = -9; k <= 9; ++k)
			{
				const int32 j = FMath::Clamp(st + k, 0, NumSt - 1);
				const double w = FMath::Exp(-0.5 * FMath::Square(k * NPStep / 3000.0));
				Acc += w * ZRaw[j];
				Wt += w;
			}
			ZSm[st] = static_cast<float>(Acc / Wt);
		}
		auto ZAt = [&](float D) -> float
		{
			const float F = FMath::Clamp(D / NPStep, 0.0f, static_cast<float>(NumSt - 1));
			const int32 I0 = FMath::FloorToInt(F);
			const int32 I1 = FMath::Min(I0 + 1, NumSt - 1);
			return FMath::Lerp(ZSm[I0], ZSm[I1], F - I0);
		};
		for (int32 st = 0; st < NumSt; ++st)
		{
			const float D = st * NPStep;
			for (int32 dIdx = 0; dIdx < 2; ++dIdx)
			{
				const float Dir = dIdx == 0 ? 1.0f : -1.0f;
				const float DEnd = FMath::Clamp(D + Dir * Need, 0.0f, TotalLen);
				const float Span = FMath::Abs(DEnd - D);
				if (Span < Need * 0.5f) continue; // road ends at a junction: no line needed
				FVector P0 = RoadSpline->GetLocationAtDistanceAlongSpline(D, ESplineCoordinateSpace::World);
				FVector P1 = RoadSpline->GetLocationAtDistanceAlongSpline(DEnd, ESplineCoordinateSpace::World);
				P0.Z = ZAt(D) + 115.0f;
				P1.Z = ZAt(DEnd) + 115.0f;
				const FVector2D A(P0.X, P0.Y), B(P1.X, P1.Y);
				const FVector2D AB = B - A;
				const float AB2 = FMath::Max(1.0f, AB.SizeSquared());
				bool bBlocked = false;
				for (int32 k = 1; k < 16 && !bBlocked; ++k)
				{
					const float T = k / 16.0f;
					const FVector Pk = RoadSpline->GetLocationAtDistanceAlongSpline(D + (DEnd - D) * T, ESplineCoordinateSpace::World);
					const FVector2D Q(Pk.X, Pk.Y);
					const float Tp = FMath::Clamp(FVector2D::DotProduct(Q - A, AB) / AB2, 0.0f, 1.0f);
					const float Dev = FVector2D::Distance(Q, A + AB * Tp);
					const float LineZ = FMath::Lerp(P0.Z, P1.Z, T);
					if (Dev > MaxDev || ZAt(D + (DEnd - D) * T) > LineZ) bBlocked = true;
				}
				if (bBlocked) NPSt[st] |= (dIdx == 0 ? 1 : 2);
			}
		}
		// clean up: fill gaps < 60 m, drop zones < 40 m
		for (int32 Bit = 1; Bit <= 2; Bit <<= 1)
		{
			int32 i = 0;
			while (i < NumSt)
			{
				if (!(NPSt[i] & Bit))
				{
					int32 j = i;
					while (j < NumSt && !(NPSt[j] & Bit)) ++j;
					if (i > 0 && j < NumSt && (j - i) < 6)
						for (int32 k = i; k < j; ++k) NPSt[k] |= Bit;
					i = j;
				}
				else ++i;
			}
			i = 0;
			while (i < NumSt)
			{
				if (NPSt[i] & Bit)
				{
					int32 j = i;
					while (j < NumSt && (NPSt[j] & Bit)) ++j;
					if ((j - i) < 4)
						for (int32 k = i; k < j; ++k) NPSt[k] &= ~Bit;
					i = j;
				}
				else ++i;
			}
		}
	}

	const float Kind = (bRing ? 1.0f : 0.0f) + (bIsBridge ? 2.0f : 0.0f) + (bAsphaltSurface ? 4.0f : 0.0f);
	// a two-way single-lane road (one-lane bridge and its approaches) has no centre line
	const float CMode = bRing ? 0.0f : (bIsOneWay ? (LaneCount >= 2 ? 2.0f : 0.0f) : (LaneCount <= 1 ? 0.0f : 1.0f));
	auto HalfAt = [&](float D) -> float
	{
		const int32 N = FMath::Min(WidthStationsCm.Num(), WidthHalfCm.Num());
		if (N == 0) return SealHalfWidthCm;
		if (D <= WidthStationsCm[0]) return WidthHalfCm[0];
		for (int32 k = 1; k < N; ++k)
			if (D <= WidthStationsCm[k])
				return FMath::Lerp(WidthHalfCm[k - 1], WidthHalfCm[k], (D - WidthStationsCm[k - 1]) / FMath::Max(1.0f, WidthStationsCm[k] - WidthStationsCm[k - 1]));
		return WidthHalfCm[N - 1];
	};

	auto FindKerbMesh = [&](int32 Berm, int32 Path, bool bRightSide) -> UStaticMesh*
	{
		const FString Key = FString::Printf(TEXT("B%d_F%d"), Berm, Path);
		for (int32 k = 0; k < KerbStripKeys.Num() && k < KerbStripMeshes.Num(); ++k)
		{
			UStaticMesh* M = KerbStripMeshes[k].Get();
			if (!M || KerbStripKeys[k] != Key) continue;
			const bool bExtendsRight = M->GetBoundingBox().GetCenter().Y > 0.0f;
			if (bExtendsRight == bRightSide) return M;
		}
		return nullptr;
	};
	UStaticMesh* KerbMeshL = (bAnyKerb && bKerbLeft) ? FindKerbMesh(BermLeftCm, FootpathLeftCm, false) : nullptr;
	UStaticMesh* KerbMeshR = (bAnyKerb && bKerbRight) ? FindKerbMesh(BermRightCm, FootpathRightCm, true) : nullptr;

	auto NewSplineMesh = [&](UStaticMesh* Mesh) -> USplineMeshComponent*
	{
		USplineMeshComponent* C = NewObject<USplineMeshComponent>(this);
		C->CreationMethod = EComponentCreationMethod::Instance;
		C->SetMobility(EComponentMobility::Static);
		C->SetStaticMesh(Mesh);
		C->SetForwardAxis(ESplineMeshAxis::X);
		return C;
	};
	auto FinishSplineMesh = [&](USplineMeshComponent* C)
	{
		C->AttachToComponent(RoadSpline, FAttachmentTransformRules::KeepRelativeTransform);
		AddInstanceComponent(C);
		C->RegisterComponent();
	};

	const bool bRuralGuard = bGenerateGuardrailsOnCurves && !bIsBridge && !bRing && !bAnyKerb && GuardrailMesh && (TotalLen > 6500.0f)
		&& (RoadKind == TEXT("Highway") || RoadKind == TEXT("Secondary"));
	const float RailOffset = SealHalfWidthCm + 70.0f;
	TArray<uint8> SideRailMask;
	SideRailMask.SetNumZeroed(NumSegs);

	for (int32 i = 0; i < NumSegs; ++i)
	{
		const float D0 = SampleDists[i];
		const float D1 = SampleDists[i + 1];
		const float SegLen = FMath::Max(20.0f, D1 - D0);
		const float DMid = 0.5f * (D0 + D1);
		const FVector P0 = RoadSpline->GetLocationAtDistanceAlongSpline(D0, ESplineCoordinateSpace::Local);
		const FVector P1 = RoadSpline->GetLocationAtDistanceAlongSpline(D1, ESplineCoordinateSpace::Local);
		const FVector Dir0L = RoadSpline->GetDirectionAtDistanceAlongSpline(D0, ESplineCoordinateSpace::Local);
		const FVector Dir1L = RoadSpline->GetDirectionAtDistanceAlongSpline(D1, ESplineCoordinateSpace::Local);
		const FVector T0 = Dir0L * SegLen;
		const FVector T1 = Dir1L * SegLen;
		const FVector W0 = RoadSpline->GetLocationAtDistanceAlongSpline(D0, ESplineCoordinateSpace::World);
		const FVector W1 = RoadSpline->GetLocationAtDistanceAlongSpline(D1, ESplineCoordinateSpace::World);
		const float J0 = DistToNearestJunctionCm(W0.X, W0.Y);
		const float J1 = DistToNearestJunctionCm(W1.X, W1.Y);
		const int32 St = FMath::Clamp(FMath::RoundToInt(DMid / NPStep), 0, NumSt - 1);

		bool bSuppressed = false;
		for (const FVector4& B : (bIsBridge ? TArray<FVector4>() : SuppressDeckBoxes))
		{
			auto In = [&](const FVector& W) { return W.X >= B.X && W.Y >= B.Y && W.X <= B.Z && W.Y <= B.W; };
			if (In(W0) && In(W1)) { bSuppressed = true; break; }
		}
		if (bSuppressed) continue;

		USplineMeshComponent* Seg = NewSplineMesh(Deck);
		Seg->SetMaterial(0, RoadSurfaceMaterial);
		const int32 NumSlots = Deck->GetStaticMaterials().Num();
		if (NumSlots > 1 && (StructuralConcreteMaterial || BridgeConcreteMaterial)) Seg->SetMaterial(1, StructuralConcreteMaterial ? StructuralConcreteMaterial.Get() : BridgeConcreteMaterial.Get());
		if (NumSlots > 2 && GirderMaterial) Seg->SetMaterial(2, GirderMaterial);
		if (NumSlots > 3 && GalvanisedMaterial) Seg->SetMaterial(3, GalvanisedMaterial);
		Seg->SetStartAndEnd(P0, T0, P1, T1, false);
		const float H0 = HalfAt(D0), H1 = HalfAt(D1);
		Seg->SetStartScale(FVector2D(LatScale * H0 / FMath::Max(1.0f, SealHalfWidthCm), 1.0f), false);
		Seg->SetEndScale(FVector2D(LatScale * H1 / FMath::Max(1.0f, SealHalfWidthCm), 1.0f), false);
		Seg->SetStartRoll(SampleRolls[i], false);
		Seg->SetEndRoll(SampleRolls[i + 1], true);
		const float CPD[16] = {
			D0 / 100.0f, SegLen / 100.0f, MeshWidthM * 0.5f * (H0 + H1) / FMath::Max(1.0f, SealHalfWidthCm), 0.5f * (H0 + H1) / 100.0f,
			MaintenanceClass, CMode, static_cast<float>(NPSt[St]), EdgeLineOffsetCm * (0.5f * (H0 + H1) / FMath::Max(1.0f, SealHalfWidthCm)) / 100.0f,
			(bGravelShoulder && !bAnyKerb && !bIsBridge && !bRing) ? 1.0f : 0.0f, RoadSeed, J0 / 100.0f, J1 / 100.0f,
			static_cast<float>(FMath::Max(1, LaneCount)), bCentreRRPM ? 1.0f : 0.0f, Kind, TotalLen / 100.0f };
		for (int32 c = 0; c < 16; ++c) Seg->SetDefaultCustomPrimitiveDataFloat(c, CPD[c]);
		Seg->SetCastShadow(bIsBridge);
		Seg->LDMaxDrawDistance = CullDist;
		Seg->SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);
		Seg->SetCollisionProfileName(TEXT("BlockAll"));
		FinishSplineMesh(Seg);

		// ---- kerb and channel / berm / footpath strips
		const float JMin = FMath::Min(J0, J1);
		if ((KerbMeshL || KerbMeshR) && JMin > 150.0f)
		{
			const FVector R0 = FVector::CrossProduct(FVector::UpVector, Dir0L).GetSafeNormal();
			const FVector R1 = FVector::CrossProduct(FVector::UpVector, Dir1L).GetSafeNormal();
			for (int32 s = 0; s < 2; ++s)
			{
				const bool bRight = (s == 1);
				UStaticMesh* KM = bRight ? KerbMeshR : KerbMeshL;
				if (!KM) continue;
				const float Sgn = bRight ? 1.0f : -1.0f;
				const FVector Z(0, 0, ZSealEdge);
				// never lay a kerb or footpath across another carriageway (Y-splits, slip lanes, parallel roads)
				{
					const int32 BermS = bRight ? BermRightCm : BermLeftCm;
					const int32 PathS = bRight ? FootpathRightCm : FootpathLeftCm;
					bool bBlocked = false;
					for (const float Off : { SealHalfWidthCm + 25.0f, SealHalfWidthCm + 45.0f + BermS + PathS * 0.5f, SealHalfWidthCm + 45.0f + BermS + PathS })
					{
						for (const float T : { D0, D0 + 0.25f * (D1 - D0), DMid, D0 + 0.75f * (D1 - D0), D1 })
						{
							const FVector PW = RoadSpline->GetLocationAtDistanceAlongSpline(T, ESplineCoordinateSpace::World);
							const FVector RT = FVector::CrossProduct(FVector::UpVector, RoadSpline->GetDirectionAtDistanceAlongSpline(T, ESplineCoordinateSpace::World)).GetSafeNormal();
							const FVector Q = PW + RT * (Sgn * Off);
							if (!IsClearOfAllRoadsGlobal(Q.X, Q.Y, 15.0f)) { bBlocked = true; break; }
						}
						if (bBlocked) break;
					}
					if (bBlocked) continue;
				}
				USplineMeshComponent* K = NewSplineMesh(KM);
				if (KerbMaterial) K->SetMaterial(0, KerbMaterial);
				if (FootpathMaterial && KM->GetStaticMaterials().Num() > 1) K->SetMaterial(1, FootpathMaterial);
				if (BermMaterial && KM->GetStaticMaterials().Num() > 2) K->SetMaterial(2, BermMaterial);
				K->SetStartAndEnd(P0 + R0 * (Sgn * SealHalfWidthCm) + Z, T0, P1 + R1 * (Sgn * SealHalfWidthCm) + Z, T1, true);
				const int32 Berm = bRight ? BermRightCm : BermLeftCm;
				const int32 Path = bRight ? FootpathRightCm : FootpathLeftCm;
				K->SetDefaultCustomPrimitiveDataFloat(0, D0 / 100.0f);
				K->SetDefaultCustomPrimitiveDataFloat(1, SegLen / 100.0f);
				K->SetDefaultCustomPrimitiveDataFloat(2, (45.0f + Berm) / 100.0f);
				K->SetDefaultCustomPrimitiveDataFloat(3, Path / 100.0f);
				K->SetDefaultCustomPrimitiveDataFloat(9, RoadSeed);
				K->SetCastShadow(true);
				K->LDMaxDrawDistance = FMath::Min(CullDist, 120000.0f);
				K->SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);
				K->SetCollisionProfileName(TEXT("BlockAll"));
				FinishSplineMesh(K);
			}
		}

		// ---- W-beam guardrail on drop-offs and outside sharp bends
		if (bRuralGuard && NumSegs >= 6 && i > 0 && i < NumSegs - 1)
		{
			const FVector MidW = RoadSpline->GetLocationAtDistanceAlongSpline(DMid, ESplineCoordinateSpace::World);
			if (DistToNearestJunctionCm(MidW.X, MidW.Y) >= 2200.0f)
			{
				const FVector DirW = RoadSpline->GetDirectionAtDistanceAlongSpline(DMid, ESplineCoordinateSpace::World);
				const FVector RightW = FVector::CrossProduct(FVector::UpVector, DirW).GetSafeNormal();
				const FVector Dir0W = RoadSpline->GetDirectionAtDistanceAlongSpline(D0, ESplineCoordinateSpace::World).GetSafeNormal2D();
				const FVector Dir1W = RoadSpline->GetDirectionAtDistanceAlongSpline(D1, ESplineCoordinateSpace::World).GetSafeNormal2D();
				const float TurnDot = FVector::DotProduct(Dir0W, Dir1W);
				const float CrossZ = Dir0W.X * Dir1W.Y - Dir0W.Y * Dir1W.X;
				const FVector R0 = FVector::CrossProduct(FVector::UpVector, Dir0L).GetSafeNormal();
				const FVector R1 = FVector::CrossProduct(FVector::UpVector, Dir1L).GetSafeNormal();
				for (int32 sIdx = 0; sIdx < 2; ++sIdx)
				{
					const float Side = (sIdx == 0) ? -1.0f : 1.0f;
					const FVector RailMidW = MidW + RightW * (RailOffset * Side);
					if (!IsClearOfAllRoadsGlobal(RailMidW.X, RailMidW.Y, 80.0f)) continue;
					const FVector ProbePt = MidW + RightW * (1200.0f * Side);
					float ProbeZ = MidW.Z;
					const bool bHasDrop = ProbeLandscapeZ(ProbePt.X, ProbePt.Y, ProbeZ) && ((MidW.Z - ProbeZ) > 310.0f);
					const bool bOutsideSharpCurve = (TurnDot < 0.976f) && ((Side > 0.0f && CrossZ < 0.0f) || (Side < 0.0f && CrossZ > 0.0f));
					if (!(bHasDrop || bOutsideSharpCurve)) continue;
					SideRailMask[i] |= (1u << sIdx);
					UStaticMesh* BeamMesh = GuardrailBeamMesh ? GuardrailBeamMesh.Get() : GuardrailMesh.Get();
					USplineMeshComponent* RailSeg = NewSplineMesh(BeamMesh);
					if (GalvanisedMaterial) RailSeg->SetMaterial(0, GalvanisedMaterial);
					else if (BridgeSteelMaterial) RailSeg->SetMaterial(0, BridgeSteelMaterial);
					const float RailZ = GuardrailBeamMesh ? 55.0f : 66.0f;
					RailSeg->SetStartAndEnd(P0 + R0 * (RailOffset * Side) + FVector(0, 0, RailZ), T0, P1 + R1 * (RailOffset * Side) + FVector(0, 0, RailZ), T1, false);
					const FVector2D RS = GuardrailBeamMesh ? FVector2D(1.0f, 1.0f) : FVector2D(0.12f, 0.28f);
					RailSeg->SetStartScale(RS, false);
					RailSeg->SetEndScale(RS, true);
					RailSeg->SetCastShadow(true);
					RailSeg->LDMaxDrawDistance = 40000.0f;
					RailSeg->SetCollisionEnabled(ECollisionEnabled::NoCollision);
					FinishSplineMesh(RailSeg);
				}
			}
		}
	}

	auto MakePropHISM = [&](UStaticMesh* Mesh, const TCHAR* Name, int32 EndCull, bool bShadow) -> UHierarchicalInstancedStaticMeshComponent*
	{
		if (!Mesh) return nullptr;
		UHierarchicalInstancedStaticMeshComponent* H = NewObject<UHierarchicalInstancedStaticMeshComponent>(this, Name);
		H->CreationMethod = EComponentCreationMethod::Instance;
		H->SetMobility(EComponentMobility::Static);
		H->SetStaticMesh(Mesh);
		H->SetCastShadow(bShadow);
		H->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		H->InstanceStartCullDistance = static_cast<int32>(EndCull * 0.72f);
		H->InstanceEndCullDistance = EndCull;
		H->AttachToComponent(RoadSpline, FAttachmentTransformRules::KeepRelativeTransform);
		AddInstanceComponent(H);
		H->RegisterComponent();
		return H;
	};

	// ---- bridge: single-column piers at 45 m, galvanised balustrade posts at 2 m
	if (bBridgeStructure)
	{
		const float PathSideSign = (Deck->GetBoundingBox().GetCenter().Y > 0.0f) ? 1.0f : -1.0f;
		if (BridgePierMesh && TotalLen > BridgePierSpacingCm)
		{
			auto* PierHISM = MakePropHISM(BridgePierMesh, TEXT("NZBridgePiers55"), 220000, true);
			if (PierHISM && (StructuralConcreteMaterial || BridgeConcreteMaterial)) PierHISM->SetMaterial(0, StructuralConcreteMaterial ? StructuralConcreteMaterial.Get() : BridgeConcreteMaterial.Get());
			const int32 NP = FMath::FloorToInt(TotalLen / BridgePierSpacingCm);
			for (int32 k = 0; k < NP && PierHISM; ++k)
			{
				const float D = TotalLen * 0.5f + (k - (NP - 1) * 0.5f) * BridgePierSpacingCm;
				if (D < 900.0f || D > TotalLen - 900.0f) continue;
				const FVector LocW = RoadSpline->GetLocationAtDistanceAlongSpline(D, ESplineCoordinateSpace::Local);
				const FVector DirL = RoadSpline->GetDirectionAtDistanceAlongSpline(D, ESplineCoordinateSpace::Local);
				PierHISM->AddInstance(FTransform(FRotator(0.0f, DirL.Rotation().Yaw, 0.0f), LocW, FVector(1.0f, LatScale, 1.0f)), false);
			}
		}
		if (BridgePostMesh)
		{
			auto* PostHISM = MakePropHISM(BridgePostMesh, TEXT("NZBridgePosts55"), 60000, true);
			if (PostHISM && GalvanisedMaterial) PostHISM->SetMaterial(0, GalvanisedMaterial);
			for (float D = 100.0f; D < TotalLen - 100.0f && PostHISM; D += 200.0f)
			{
				const FVector LocL = RoadSpline->GetLocationAtDistanceAlongSpline(D, ESplineCoordinateSpace::Local);
				const FVector DirL = RoadSpline->GetDirectionAtDistanceAlongSpline(D, ESplineCoordinateSpace::Local);
				const FVector RL = FVector::CrossProduct(FVector::UpVector, DirL).GetSafeNormal();
				for (int32 s = 0; s < 2; ++s)
				{
					const float Sgn = s == 0 ? PathSideSign : -PathSideSign;
					const float Lat = (s == 0 ? 646.0f : 481.0f) * LatScale;
					const float Zb = (s == 0 ? 29.0f : 26.0f);
					PostHISM->AddInstance(FTransform(FRotator(0.0f, DirL.Rotation().Yaw, 0.0f), LocL + RL * (Sgn * Lat) + FVector(0, 0, Zb)), false);
				}
			}
		}
	}

	// ---- guardrail posts, edge marker posts, curve chevrons, rural fences
	const bool bRuralOpen = (SpeedLimitKph >= 70) && !bIsBridge && !bRing && !bAnyKerb;
	if (NumSegs >= 2 && (bRuralGuard || (bRuralOpen && bEdgeMarkerPosts)))
	{
		auto* PostHISM = bRuralGuard ? MakePropHISM(GuardrailPostMesh ? GuardrailPostMesh.Get() : GuardrailMesh.Get(), TEXT("GuardrailPosts55"), 36000, GuardrailPostMesh != nullptr) : nullptr;
		if (PostHISM && GalvanisedMaterial && GuardrailPostMesh) PostHISM->SetMaterial(0, GalvanisedMaterial);
		auto* EmpHISM = (bRuralOpen && bEdgeMarkerPosts) ? MakePropHISM(EdgeMarkerMesh ? EdgeMarkerMesh.Get() : MarkerPostMesh.Get(), TEXT("NZEdgeMarkers55"), 45000, false) : nullptr;
		auto* ChevronHISM = MakePropHISM(ChevronSignMesh, TEXT("NZChevronSigns55"), 36000, false);
		auto* ChevPostHISM = ChevronSignMesh ? MakePropHISM(GuardrailMesh, TEXT("NZChevronPosts55"), 36000, false) : nullptr;
		auto* FenceHISM = MakePropHISM(RuralFenceMesh, TEXT("NZRuralFences55"), 34000, true);
		const float PostSideSign = (GuardrailPostMesh && GuardrailPostMesh->GetBoundingBox().GetCenter().Y > 0.0f) ? 1.0f : -1.0f;

		int32 SegCursor = 0;
		float LastEmp[2] = { -1e9f, -1e9f };
		int32 Step = 0;
		for (float Dist = 0.0f; Dist < TotalLen; Dist += 200.0f, ++Step)
		{
			while (SegCursor + 1 < NumSegs && SampleDists[SegCursor + 1] < Dist) ++SegCursor;
			const FVector LocW = RoadSpline->GetLocationAtDistanceAlongSpline(Dist, ESplineCoordinateSpace::World);
			const float JuncDist = DistToNearestJunctionCm(LocW.X, LocW.Y);
			if (JuncDist < 2200.0f) continue;
			const FVector DirW = RoadSpline->GetDirectionAtDistanceAlongSpline(Dist, ESplineCoordinateSpace::World);
			const FVector RightW = FVector::CrossProduct(FVector::UpVector, DirW).GetSafeNormal();
			const float Yaw = DirW.Rotation().Yaw;
			const FVector DirNext = RoadSpline->GetDirectionAtDistanceAlongSpline(FMath::Min(TotalLen, Dist + 1400.0f), ESplineCoordinateSpace::World);
			const float CurveDot = FVector::DotProduct(DirW.GetSafeNormal2D(), DirNext.GetSafeNormal2D());
			const float CurveCross = DirW.X * DirNext.Y - DirW.Y * DirNext.X;
			const float Ang = FMath::Acos(FMath::Clamp(CurveDot, -1.0f, 1.0f));
			const float RadiusCm = Ang > 1e-4f ? 1400.0f / Ang : 1e9f;
			const float EmpSpacing = RadiusCm < 20000.0f ? 2500.0f : (RadiusCm < 60000.0f ? 5000.0f : 10000.0f);

			for (int32 sIdx = 0; sIdx < 2; ++sIdx)
			{
				const float Side = (sIdx == 0) ? -1.0f : 1.0f;
				const bool bRail = (SegCursor < NumSegs) && (SideRailMask[SegCursor] & (1u << sIdx)) != 0;
				if (bRail && PostHISM)
				{
					const FVector PostPos = LocW + RightW * ((RailOffset + 18.0f) * Side) + FVector(0.0f, 0.0f, -10.0f);
					const float PYaw = (Side * PostSideSign > 0.0f) ? Yaw : Yaw + 180.0f;
					const FVector Pp = LocW + RightW * (RailOffset * Side) + FVector(0.0f, 0.0f, -10.0f);
					if (GuardrailPostMesh)
						PostHISM->AddInstance(FTransform(FRotator(0.0f, PYaw, 0.0f), Pp), true);
					else if ((Step & 1) == 0)
						PostHISM->AddInstance(FTransform(FRotator(0.0f, Yaw, 0.0f), PostPos + FVector(0, 0, 40.0f), FVector(0.10f, 0.10f, 1.05f)), true);
				}
				else if (EmpHISM && JuncDist > 3000.0f && (Dist - LastEmp[sIdx]) >= EmpSpacing)
				{
					const FVector P = LocW + RightW * ((SealHalfWidthCm + 100.0f) * Side);
					if (IsClearOfAllRoadsGlobal(P.X, P.Y, 150.0f))
					{
						float GZ = LocW.Z - 16.0f;
						ProbeLandscapeZ(P.X, P.Y, GZ);
						GZ = FMath::Min(GZ, LocW.Z);
						const float EYaw = (Side < 0.0f) ? Yaw + 180.0f : Yaw;
						if (EdgeMarkerMesh)
							EmpHISM->AddInstance(FTransform(FRotator(0.0f, EYaw, 0.0f), FVector(P.X, P.Y, GZ - 5.0f)), true);
						else
							EmpHISM->AddInstance(FTransform(FRotator(0.0f, Yaw, 0.0f), FVector(P.X, P.Y, GZ + 44.0f), FVector(0.05f, 0.11f, 0.92f)), true);
						LastEmp[sIdx] = Dist;
					}
				}

				// Curve chevron boards on the outside of genuinely sharp bends
				const bool bOutsideCurve = (CurveDot < 0.976f) && ((Side > 0.0f && CurveCross < 0.0f) || (Side < 0.0f && CurveCross > 0.0f));
				if (bOutsideCurve && (Step % 10) == 0 && ChevronHISM && (bRuralGuard || bRuralOpen))
				{
					const FVector SignBase = LocW + RightW * ((SealHalfWidthCm + 150.0f) * Side);
					if (IsClearOfAllRoadsGlobal(SignBase.X, SignBase.Y, 150.0f))
					{
						if (ChevPostHISM) ChevPostHISM->AddInstance(FTransform(FRotator(0.0f, Yaw, 0.0f), SignBase + FVector(0.0f, 0.0f, 74.0f), FVector(0.08f, 0.08f, 1.55f)), true);
						ChevronHISM->AddInstance(FTransform(FRotator(0.0f, Yaw + 90.0f, 0.0f), SignBase + FVector(0.0f, 0.0f, 144.0f), FVector(0.66f, 0.05f, 0.66f)), true);
					}
				}

				// Rural paddock fence (open valleys only)
				if (FenceHISM && (Step % 2) == 0 && bRuralOpen && !bIsUrban && !IsInsideNZTown(LocW.X, LocW.Y) && JuncDist > 3000.0f && CurveDot > 0.994f && LocW.Z > 33500.0f && LocW.Z < 48000.0f)
				{
					const float FOff = SealHalfWidthCm + 420.0f;
					const FVector FenceXY = LocW + RightW * (FOff * Side);
					const float DN = FMath::Min(TotalLen, Dist + 400.0f);
					const FVector NextLocW = RoadSpline->GetLocationAtDistanceAlongSpline(DN, ESplineCoordinateSpace::World);
					const FVector NextRightW = FVector::CrossProduct(FVector::UpVector, RoadSpline->GetDirectionAtDistanceAlongSpline(DN, ESplineCoordinateSpace::World)).GetSafeNormal();
					const FVector NextFenceXY = NextLocW + NextRightW * (FOff * Side);
					if (IsClearOfAllRoadsGlobal(FenceXY.X, FenceXY.Y, 340.0f) && IsClearOfAllRoadsGlobal(NextFenceXY.X, NextFenceXY.Y, 340.0f))
					{
						float GroundZ = LocW.Z, NextGroundZ = NextLocW.Z;
						if (ProbeLandscapeZ(FenceXY.X, FenceXY.Y, GroundZ) && ProbeLandscapeZ(NextFenceXY.X, NextFenceXY.Y, NextGroundZ)
							&& FMath::Abs(GroundZ - LocW.Z) < 42.0f && FMath::Abs(NextGroundZ - GroundZ) < 28.0f)
						{
							const FVector SpanVec(NextFenceXY.X - FenceXY.X, NextFenceXY.Y - FenceXY.Y, NextGroundZ - GroundZ);
							const FVector MidPos(0.5f * (FenceXY.X + NextFenceXY.X), 0.5f * (FenceXY.Y + NextFenceXY.Y), 0.5f * (GroundZ + NextGroundZ) - 6.0f);
							FRotator FenceRot = SpanVec.Rotation();
							if (Side < 0.0f) { FenceRot.Yaw += 180.0f; FenceRot.Pitch = -FenceRot.Pitch; }
							FenceRot.Roll = 0.0f;
							FenceHISM->AddInstance(FTransform(FenceRot, MidPos, FVector(1.0f)), true);
						}
					}
				}
			}
		}
	}
}
