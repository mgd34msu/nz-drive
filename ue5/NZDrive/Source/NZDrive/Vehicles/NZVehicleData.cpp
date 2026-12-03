#include "Vehicles/NZVehicleData.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Dom/JsonObject.h"

namespace
{
	TArray<FNZCarSpec>& Storage()
	{
		static TArray<FNZCarSpec> Cars;
		return Cars;
	}

	FVector ReadVec(const TArray<TSharedPtr<FJsonValue>>& A, const FVector& Def = FVector::ZeroVector)
	{
		if (A.Num() < 3) return Def;
		return FVector(A[0]->AsNumber(), A[1]->AsNumber(), A[2]->AsNumber());
	}

	FVector ObjVec(const TSharedPtr<FJsonObject>& O, const TCHAR* Field, const FVector& Def)
	{
		const TArray<TSharedPtr<FJsonValue>>* A = nullptr;
		return (O.IsValid() && O->TryGetArrayField(Field, A)) ? ReadVec(*A, Def) : Def;
	}

	double Num(const TSharedPtr<FJsonObject>& O, const TCHAR* Field, double Def)
	{
		double V = Def;
		if (O.IsValid()) O->TryGetNumberField(Field, V);
		return V;
	}

	FString Str(const TSharedPtr<FJsonObject>& O, const TCHAR* Field, const FString& Def = FString())
	{
		FString V = Def;
		if (O.IsValid()) O->TryGetStringField(Field, V);
		return V;
	}

	void LoadFromJson(TArray<FNZCarSpec>& Cars)
	{
		const FString Path = FPaths::ProjectContentDir() / TEXT("NZData/garage_cars.json");
		FString Text;
		if (!FFileHelper::LoadFileToString(Text, *Path)) return;
		TSharedPtr<FJsonObject> Root;
		if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Root) || !Root.IsValid()) return;
		const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
		if (!Root->TryGetArrayField(TEXT("cars"), Arr)) return;
		for (const TSharedPtr<FJsonValue>& V : *Arr)
		{
			const TSharedPtr<FJsonObject> O = V->AsObject();
			if (!O.IsValid()) continue;
			FNZCarSpec S;
			S.Id = Str(O, TEXT("id"));
			S.Year = (int32)Num(O, TEXT("year"), 2020);
			S.Make = Str(O, TEXT("make"));
			S.Model = Str(O, TEXT("model"), S.Id);
			S.Generation = Str(O, TEXT("generation"));
			S.Category = Str(O, TEXT("category"));
			S.PIRating = (int32)Num(O, TEXT("pi"), 800);
			S.BodyMesh = Str(O, TEXT("body_mesh"));
			S.MeshAssetPath = S.BodyMesh;
			const TArray<TSharedPtr<FJsonValue>>* L = nullptr;
			if (O->TryGetArrayField(TEXT("wheel_meshes"), L)) for (auto& X : *L) S.WheelMeshes.Add(X->AsString());
			if (O->TryGetArrayField(TEXT("caliper_meshes"), L)) for (auto& X : *L) S.CaliperMeshes.Add(X->AsString());
			if (O->TryGetArrayField(TEXT("hubs_cm"), L)) for (auto& X : *L) S.HubsCm.Add(ReadVec(X->AsArray()));
			if (O->TryGetArrayField(TEXT("tyre_radius_cm"), L)) for (auto& X : *L) S.TyreRadiusCm.Add((float)X->AsNumber());
			if (O->TryGetArrayField(TEXT("tyre_width_cm"), L)) for (auto& X : *L) S.TyreWidthCm.Add((float)X->AsNumber());
			if (O->TryGetArrayField(TEXT("head_lamps_cm"), L)) for (auto& X : *L) S.HeadLampsCm.Add(ReadVec(X->AsArray()));
			if (O->TryGetArrayField(TEXT("tail_lamps_cm"), L)) for (auto& X : *L) S.TailLampsCm.Add(ReadVec(X->AsArray()));
			S.BodyMinCm = ObjVec(O, TEXT("body_min_cm"), S.BodyMinCm);
			S.BodyMaxCm = ObjVec(O, TEXT("body_max_cm"), S.BodyMaxCm);
			S.CockpitEyeCm = ObjVec(O, TEXT("cockpit_eye_cm"), S.CockpitEyeCm);
			O->TryGetBoolField(TEXT("open_top"), S.bOpenTop);
			S.Licence = Str(O, TEXT("licence"));
			const TSharedPtr<FJsonObject>* Drv = nullptr;
			if (O->TryGetObjectField(TEXT("driver"), Drv))
			{
				S.DriverSeatCm = ObjVec(*Drv, TEXT("seat_cm"), S.DriverSeatCm);
				S.DriverMesh = Str(*Drv, TEXT("mesh"));
				S.DriverFPMesh = Str(*Drv, TEXT("fp_mesh"));
			}
			const TSharedPtr<FJsonObject>* Ph = nullptr;
			if (O->TryGetObjectField(TEXT("physics"), Ph))
			{
				const TSharedPtr<FJsonObject> P = *Ph;
				S.MassKg = (float)Num(P, TEXT("mass_kg"), S.MassKg);
				S.Horsepower = (float)Num(P, TEXT("power_hp"), S.Horsepower);
				S.PeakTorqueNm = (float)Num(P, TEXT("torque_nm"), S.PeakTorqueNm);
				S.RedlineRPM = (float)Num(P, TEXT("redline_rpm"), S.RedlineRPM);
				S.IdleRPM = (float)Num(P, TEXT("idle_rpm"), S.IdleRPM);
				S.TopSpeedKph = (float)Num(P, TEXT("top_speed_kph"), S.TopSpeedKph);
				const FString Dt = Str(P, TEXT("drivetrain"), TEXT("RWD"));
				S.Drivetrain = Dt.Equals(TEXT("AWD"), ESearchCase::IgnoreCase) ? ENZDrivetrain::AWD
					: Dt.Equals(TEXT("FWD"), ESearchCase::IgnoreCase) ? ENZDrivetrain::FWD : ENZDrivetrain::RWD;
				S.FrontTorqueRatio = (float)Num(P, TEXT("front_torque_ratio"), S.Drivetrain == ENZDrivetrain::AWD ? 0.35 : 0.0);
				S.EnginePosition = Str(P, TEXT("engine_position"), S.EnginePosition);
				if (P->TryGetArrayField(TEXT("gear_ratios"), L)) for (auto& X : *L) S.GearRatios.Add((float)X->AsNumber());
				S.FinalDrive = (float)Num(P, TEXT("final_drive"), S.FinalDrive);
				S.MaxSteerDeg = (float)Num(P, TEXT("max_steer_deg"), S.MaxSteerDeg);
				S.DragCoefficient = (float)Num(P, TEXT("drag_coefficient"), S.DragCoefficient);
				S.TyreGrip = (float)Num(P, TEXT("tyre_grip"), S.TyreGrip);
			}
			const TSharedPtr<FJsonObject>* Cl = nullptr;
			if (O->TryGetObjectField(TEXT("cluster"), Cl) && Cl->IsValid())
			{
				FNZClusterLayout& K = S.Cluster;
				K.bValid = true;
				K.Aspect = (float)Num(*Cl, TEXT("aspect"), 2.6667);
				auto Col = [](const TSharedPtr<FJsonObject>& J, const TCHAR* F, FLinearColor Def)
				{
					const TArray<TSharedPtr<FJsonValue>>* A = nullptr;
					if (J.IsValid() && J->TryGetArrayField(F, A) && A->Num() >= 3)
						return FLinearColor(FColor((uint8)(*A)[0]->AsNumber(), (uint8)(*A)[1]->AsNumber(), (uint8)(*A)[2]->AsNumber()));
					return Def;
				};
				for (const TCHAR* ListName : { TEXT("needles"), TEXT("arcs") })
				{
					const TArray<TSharedPtr<FJsonValue>>* DL = nullptr;
					if (!(*Cl)->TryGetArrayField(ListName, DL)) continue;
					for (auto& DV : *DL)
					{
						const TSharedPtr<FJsonObject> DO = DV->AsObject();
						if (!DO.IsValid()) continue;
						FNZClusterDial D;
						D.Kind = Str(DO, TEXT("kind"), TEXT("rpm"));
						const TArray<TSharedPtr<FJsonValue>>* CA = nullptr;
						if (DO->TryGetArrayField(TEXT("c"), CA) && CA->Num() >= 2) D.C = FVector2D((*CA)[0]->AsNumber(), (*CA)[1]->AsNumber());
						D.R = (float)Num(DO, TEXT("r"), 0.4); D.R0 = (float)Num(DO, TEXT("r0"), 0.0); D.R1 = (float)Num(DO, TEXT("r1"), 0.0);
						D.A0 = (float)Num(DO, TEXT("a0"), 135.0); D.A1 = (float)Num(DO, TEXT("a1"), 405.0);
						D.Max = (float)Num(DO, TEXT("max"), 10000.0); D.Red = (float)Num(DO, TEXT("red"), 0.0);
						D.Segments = (int32)Num(DO, TEXT("segments"), 0.0);
						D.Color = Col(DO, TEXT("color"), FLinearColor::Red);
						D.RedColor = Col(DO, TEXT("red_color"), FLinearColor::Red);
						K.Dials.Add(D);
					}
				}
				const TSharedPtr<FJsonObject>* T = nullptr;
				if ((*Cl)->TryGetObjectField(TEXT("speed_text"), T) && T->IsValid())
					K.SpeedText = FVector(Num(*T, TEXT("x"), -1), Num(*T, TEXT("y"), -1), Num(*T, TEXT("h"), 0.1));
				if ((*Cl)->TryGetObjectField(TEXT("gear_text"), T) && T->IsValid())
				{
					K.GearText = FVector(Num(*T, TEXT("x"), -1), Num(*T, TEXT("y"), -1), Num(*T, TEXT("h"), 0.1));
					K.GearColor = Col(*T, TEXT("color"), FLinearColor::White);
				}
			}
			const TArray<TSharedPtr<FJsonValue>>* NL = nullptr;
			if (O->TryGetArrayField(TEXT("needles"), NL))
			{
				for (auto& NV : *NL)
				{
					const TSharedPtr<FJsonObject> NO = NV->AsObject();
					if (!NO.IsValid()) continue;
					FNZNeedleSpec N;
					N.Mesh = Str(NO, TEXT("mesh")); N.Kind = Str(NO, TEXT("kind"), TEXT("rpm"));
					N.Pivot = ObjVec(NO, TEXT("pivot_cm"), FVector::ZeroVector);
					N.Axis = ObjVec(NO, TEXT("axis"), FVector(-1, 0, 0)).GetSafeNormal();
					N.MinValue = (float)Num(NO, TEXT("min_value"), 0.0); N.MaxValue = (float)Num(NO, TEXT("max_value"), 8000.0);
					N.MinAngle = (float)Num(NO, TEXT("min_angle_deg"), 0.0); N.MaxAngle = (float)Num(NO, TEXT("max_angle_deg"), 270.0);
					if (!N.Mesh.IsEmpty()) S.Needles.Add(N);
				}
			}
			if (O->TryGetArrayField(TEXT("mirrors"), NL))
			{
				for (auto& MV : *NL)
				{
					const TSharedPtr<FJsonObject> MO = MV->AsObject();
					if (!MO.IsValid()) continue;
					FNZMirrorSpec M;
					M.Slot = Str(MO, TEXT("slot")); M.Kind = Str(MO, TEXT("kind"), TEXT("interior"));
					M.Centre = ObjVec(MO, TEXT("centre_cm"), FVector::ZeroVector);
					M.Normal = ObjVec(MO, TEXT("normal"), FVector(-1, 0, 0)).GetSafeNormal();
					M.Width = (float)Num(MO, TEXT("width_cm"), 25.0); M.Height = (float)Num(MO, TEXT("height_cm"), 7.0);
					S.Mirrors.Add(M);
				}
			}
			if (O->TryGetArrayField(TEXT("readouts"), NL)) for (auto& RV : *NL) S.Readouts.Add(RV->AsString());
			const TSharedPtr<FJsonObject>* Au = nullptr;
			if (O->TryGetObjectField(TEXT("audio"), Au)) S.EngineSound = Str(*Au, TEXT("engine"));
			if (O->TryGetArrayField(TEXT("paints"), L))
			{
				for (auto& X : *L)
				{
					const TSharedPtr<FJsonObject> PO = X->AsObject();
					if (!PO.IsValid()) continue;
					FNZPaintOption Opt;
					Opt.Name = Str(PO, TEXT("name"));
					const FVector C = ObjVec(PO, TEXT("color"), FVector(0.5, 0.01, 0.01));
					Opt.Color = FLinearColor(C.X, C.Y, C.Z, 1.0f);
					Opt.Finish = Str(PO, TEXT("finish"), TEXT("solid"));
					S.Paints.Add(Opt);
				}
			}
			if (S.Paints.Num() == 0)
			{
				FNZPaintOption Opt;
				Opt.Name = TEXT("Factory");
				S.Paints.Add(Opt);
			}
			if (!S.BodyMesh.IsEmpty() && S.WheelMeshes.Num() == 4) Cars.Add(MoveTemp(S));
		}
	}
}

const TArray<FNZCarSpec>& FNZCarCatalog::GetAllCars()
{
	TArray<FNZCarSpec>& Cars = Storage();
	if (Cars.Num() > 0) return Cars;
	LoadFromJson(Cars);
	if (Cars.Num() == 0)
	{
		// Last-resort entry so the pawn always has something to drive (garage_cars.json missing).
		FNZCarSpec S;
		S.Id = TEXT("fallback_sportscar");
		S.Make = TEXT("Epic");
		S.Model = TEXT("Vehicle Template SportsCar");
		S.BodyMesh = TEXT("/Game/Vehicles/SportsCar/SM_SportsCar.SM_SportsCar");
		for (int32 i = 0; i < 4; ++i) S.WheelMeshes.Add(TEXT("/Game/Vehicles/SportsCar/SM_SportsCar_Wheel.SM_SportsCar_Wheel"));
		FNZPaintOption Opt;
		Opt.Name = TEXT("Factory");
		S.Paints.Add(Opt);
		Cars.Add(S);
		UE_LOG(LogTemp, Warning, TEXT("[NZCarCatalog] garage_cars.json missing or empty; using the template SportsCar"));
	}
	else
	{
		UE_LOG(LogTemp, Display, TEXT("[NZCarCatalog] %d garage cars loaded"), Cars.Num());
	}
	return Cars;
}

int32 FNZCarCatalog::FindIndexById(const FString& Id)
{
	const TArray<FNZCarSpec>& Cars = GetAllCars();
	for (int32 i = 0; i < Cars.Num(); ++i)
	{
		if (Cars[i].Id.Equals(Id, ESearchCase::IgnoreCase)) return i;
	}
	return INDEX_NONE;
}

void FNZCarCatalog::GetGarageWindow(int32 SelectedIndex, int32 VisibleRows, int32& OutFirst, int32& OutLast)
{
	const int32 N = GetAllCars().Num();
	VisibleRows = FMath::Max(1, VisibleRows);
	OutFirst = FMath::Clamp(SelectedIndex - VisibleRows / 2, 0, FMath::Max(0, N - VisibleRows));
	OutLast = FMath::Min(N - 1, OutFirst + VisibleRows - 1);
}

void FNZCarCatalog::Reload()
{
	Storage().Reset();
	GetAllCars();
}
