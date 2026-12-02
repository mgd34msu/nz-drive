#include "Vehicles/NZVehicleData.h"

static FNZPaintOption MakePaint(const TCHAR* Name, float R, float G, float B)
{
	FNZPaintOption Opt;
	Opt.Name = Name;
	Opt.Color = FLinearColor(R, G, B, 1.0f);
	return Opt;
}

const TArray<FNZCarSpec>& FNZCarCatalog::GetAllCars()
{
	static TArray<FNZCarSpec> Cars;
	if (Cars.Num() > 0)
	{
		return Cars;
	}

	auto Add = [&](const TCHAR* Id, int32 Year, const TCHAR* Make, const TCHAR* Model, const TCHAR* Cat,
		int32 PIRatingVal, float HP, float Torque, float Mass, float Redline, float TopKph,
		ENZDrivetrain Drive, float FrontBias, float SuspDrop, float Grip, const TCHAR* MeshPath,
		std::initializer_list<FNZPaintOption> Paints)
	{
		FNZCarSpec S;
		S.Id = Id;
		S.Year = Year;
		S.Make = Make;
		S.Model = Model;
		S.Category = Cat;
		S.PIRating = PIRatingVal;
		S.Horsepower = HP;
		S.PeakTorqueNm = Torque;
		S.MassKg = Mass;
		S.RedlineRPM = Redline;
		S.TopSpeedKph = TopKph;
		S.Drivetrain = Drive;
		S.FrontTorqueRatio = FrontBias;
		S.SuspensionMaxDropCm = SuspDrop;
		S.TireFrictionScale = Grip;
		S.MeshAssetPath = MeshPath;
		S.Paints.Append(Paints.begin(), Paints.size());
		Cars.Add(MoveTemp(S));
	};

	const TCHAR* FerrariMesh = TEXT("/Game/Vehicles/Ferrari458/SM_Ferrari458_Body.SM_Ferrari458_Body");
	const TCHAR* AventadorMesh = TEXT("/Game/Vehicles/Aventador/SM_Aventador_Body.SM_Aventador_Body");

	// 20 Real-World Cars across 1969-2024 and 14 Brands!
	Add(TEXT("ferrari_458_spider"), 2011, TEXT("Ferrari"), TEXT("458 Spider"), TEXT("MODERN SUPERCAR"), 912, 562, 540, 1535, 9000, 320, ENZDrivetrain::RWD, 0.0f, 10.f, 3.2f, FerrariMesh,
		{ MakePaint(TEXT("Rosso Corsa"), 0.76f, 0.008f, 0.006f), MakePaint(TEXT("Giallo Modena"), 0.92f, 0.62f, 0.02f), MakePaint(TEXT("Blu Tour de France"), 0.025f, 0.095f, 0.48f) });
	Add(TEXT("lamborghini_aventador"), 2012, TEXT("Lamborghini"), TEXT("Aventador LP700-4"), TEXT("V12 SUPERCAR"), 945, 700, 690, 1575, 8500, 350, ENZDrivetrain::AWD, 0.30f, 10.f, 3.3f, AventadorMesh,
		{ MakePaint(TEXT("Arancio Argos"), 0.88f, 0.14f, 0.012f), MakePaint(TEXT("Giallo Orion"), 0.94f, 0.66f, 0.015f), MakePaint(TEXT("Bianco Isis"), 0.84f, 0.85f, 0.86f) });
	Add(TEXT("r34_gtr"), 1999, TEXT("Nissan"), TEXT("Skyline GT-R V-Spec (R34)"), TEXT("JDM ICON"), 768, 345, 410, 1560, 8000, 278, ENZDrivetrain::AWD, 0.32f, 13.f, 2.9f, FerrariMesh,
		{ MakePaint(TEXT("Bayside Blue"), 0.015f, 0.11f, 0.58f), MakePaint(TEXT("Midnight Purple II"), 0.09f, 0.02f, 0.18f), MakePaint(TEXT("Millennium Jade"), 0.26f, 0.32f, 0.24f) });
	Add(TEXT("boss_429"), 1969, TEXT("Ford"), TEXT("Mustang Boss 429"), TEXT("CLASSIC MUSCLE"), 645, 420, 610, 1740, 6200, 235, ENZDrivetrain::RWD, 0.0f, 16.f, 2.3f, FerrariMesh,
		{ MakePaint(TEXT("Grabber Blue"), 0.03f, 0.24f, 0.64f), MakePaint(TEXT("Raven Black"), 0.02f, 0.02f, 0.025f), MakePaint(TEXT("Wimbledon White"), 0.82f, 0.80f, 0.72f) });
	Add(TEXT("hakosuka_71"), 1971, TEXT("Nissan"), TEXT("Skyline 2000GT-R (Hakosuka)"), TEXT("RETRO JDM"), 590, 185, 195, 1100, 7500, 215, ENZDrivetrain::RWD, 0.0f, 14.f, 2.4f, FerrariMesh,
		{ MakePaint(TEXT("Silver Metallic"), 0.52f, 0.55f, 0.58f), MakePaint(TEXT("Safari Gold"), 0.55f, 0.34f, 0.09f) });
	Add(TEXT("porsche_73_rs"), 1973, TEXT("Porsche"), TEXT("911 Carrera RS 2.7"), TEXT("CLASSIC SPORTS"), 682, 230, 255, 1075, 7300, 245, ENZDrivetrain::RWD, 0.0f, 13.f, 2.7f, FerrariMesh,
		{ MakePaint(TEXT("Grand Prix White"), 0.86f, 0.85f, 0.82f), MakePaint(TEXT("Viper Green"), 0.04f, 0.42f, 0.08f), MakePaint(TEXT("Signal Orange"), 0.85f, 0.18f, 0.02f) });
	Add(TEXT("ferrari_288_gto"), 1984, TEXT("Ferrari"), TEXT("288 GTO"), TEXT("80S SUPERCAR"), 815, 400, 496, 1160, 7800, 305, ENZDrivetrain::RWD, 0.0f, 11.f, 2.9f, FerrariMesh,
		{ MakePaint(TEXT("Rosso Corsa"), 0.68f, 0.015f, 0.02f), MakePaint(TEXT("Giallo Modena"), 0.90f, 0.60f, 0.02f) });
	Add(TEXT("ae86_trueno"), 1987, TEXT("Toyota"), TEXT("Sprinter Trueno GT-Apex (AE86)"), TEXT("TOUGE DRIFT"), 585, 155, 162, 940, 7800, 208, ENZDrivetrain::RWD, 0.0f, 14.f, 2.2f, FerrariMesh,
		{ MakePaint(TEXT("High-Tech Panda White"), 0.86f, 0.86f, 0.84f), MakePaint(TEXT("Super Red"), 0.62f, 0.03f, 0.03f) });
	Add(TEXT("miata_na"), 1989, TEXT("Mazda"), TEXT("MX-5 Miata (NA)"), TEXT("CLASSIC ROADSTER"), 560, 135, 150, 955, 7200, 204, ENZDrivetrain::RWD, 0.0f, 13.f, 2.5f, FerrariMesh,
		{ MakePaint(TEXT("Classic Red"), 0.68f, 0.02f, 0.02f), MakePaint(TEXT("Mariner Blue"), 0.03f, 0.18f, 0.62f), MakePaint(TEXT("British Racing Green"), 0.02f, 0.10f, 0.04f) });
	Add(TEXT("supra_a80"), 1994, TEXT("Toyota"), TEXT("Supra RZ (A80)"), TEXT("90S JDM LEGEND"), 755, 340, 450, 1510, 7200, 285, ENZDrivetrain::RWD, 0.0f, 12.f, 2.8f, FerrariMesh,
		{ MakePaint(TEXT("Renaissance Red"), 0.64f, 0.02f, 0.02f), MakePaint(TEXT("Royal Sapphire"), 0.02f, 0.06f, 0.36f), MakePaint(TEXT("Super White II"), 0.88f, 0.88f, 0.88f) });
	Add(TEXT("wrx_sti_gc8"), 1995, TEXT("Subaru"), TEXT("Impreza WRX STI (GC8)"), TEXT("NZ RALLY LEGEND"), 740, 295, 360, 1240, 7800, 252, ENZDrivetrain::AWD, 0.45f, 19.f, 3.0f, FerrariMesh,
		{ MakePaint(TEXT("World Rally Blue"), 0.02f, 0.09f, 0.48f), MakePaint(TEXT("Feather White"), 0.86f, 0.86f, 0.84f) });
	Add(TEXT("defender_110"), 1997, TEXT("Land Rover"), TEXT("Defender 110 Alpine"), TEXT("NZ BACKCOUNTRY 4X4"), 510, 235, 390, 1980, 5600, 175, ENZDrivetrain::AWD, 0.50f, 26.f, 2.7f, AventadorMesh,
		{ MakePaint(TEXT("Keswick Green"), 0.05f, 0.14f, 0.07f), MakePaint(TEXT("Eastnor Sand"), 0.46f, 0.36f, 0.22f) });
	Add(TEXT("evo_v_gsr"), 1998, TEXT("Mitsubishi"), TEXT("Lancer Evolution V GSR"), TEXT("NZ RALLY LEGEND"), 752, 300, 385, 1360, 7500, 258, ENZDrivetrain::AWD, 0.44f, 18.f, 3.0f, FerrariMesh,
		{ MakePaint(TEXT("Scotia White"), 0.88f, 0.88f, 0.88f), MakePaint(TEXT("Dandelion Yellow"), 0.90f, 0.62f, 0.02f) });
	Add(TEXT("rx7_spirit_r"), 2002, TEXT("Mazda"), TEXT("RX-7 Spirit R (FD3S)"), TEXT("ROTARY LEGEND"), 762, 300, 325, 1270, 8500, 268, ENZDrivetrain::RWD, 0.0f, 12.f, 2.9f, FerrariMesh,
		{ MakePaint(TEXT("Titanium Grey"), 0.22f, 0.24f, 0.27f), MakePaint(TEXT("Innocent Blue"), 0.02f, 0.09f, 0.42f) });
	Add(TEXT("nsx_r_na2"), 2005, TEXT("Honda"), TEXT("NSX-R (NA2)"), TEXT("JDM SUPERCAR"), 780, 315, 320, 1270, 8200, 280, ENZDrivetrain::RWD, 0.0f, 11.f, 3.0f, AventadorMesh,
		{ MakePaint(TEXT("Championship White"), 0.88f, 0.86f, 0.78f), MakePaint(TEXT("Imola Orange"), 0.82f, 0.20f, 0.015f) });
	Add(TEXT("bmw_m3_e92"), 2008, TEXT("BMW"), TEXT("M3 Coupe (E92)"), TEXT("MODERN CLASSIC GT"), 785, 420, 410, 1655, 8400, 290, ENZDrivetrain::RWD, 0.0f, 13.f, 2.9f, FerrariMesh,
		{ MakePaint(TEXT("Interlagos Blue"), 0.025f, 0.08f, 0.38f), MakePaint(TEXT("Melbourne Red"), 0.56f, 0.02f, 0.03f) });
	Add(TEXT("hsv_maloo_gts"), 2015, TEXT("Holden HSV"), TEXT("GTS Maloo LSA"), TEXT("NZ/AU MUSCLE UTE"), 805, 585, 740, 1840, 6500, 288, ENZDrivetrain::RWD, 0.0f, 15.f, 2.6f, FerrariMesh,
		{ MakePaint(TEXT("Jungle Green"), 0.06f, 0.36f, 0.05f), MakePaint(TEXT("Sting Red"), 0.68f, 0.02f, 0.02f) });
	Add(TEXT("ranger_raptor"), 2019, TEXT("Ford"), TEXT("Ranger Raptor"), TEXT("OFF-ROAD TRUCK"), 675, 405, 583, 2350, 6200, 205, ENZDrivetrain::AWD, 0.48f, 28.f, 2.9f, AventadorMesh,
		{ MakePaint(TEXT("Code Orange"), 0.82f, 0.12f, 0.015f), MakePaint(TEXT("Conquer Grey"), 0.28f, 0.32f, 0.36f) });
	Add(TEXT("porsche_992_gt3"), 2022, TEXT("Porsche"), TEXT("911 GT3 (992)"), TEXT("TRACK WEAPON"), 882, 510, 470, 1435, 9000, 320, ENZDrivetrain::RWD, 0.0f, 10.f, 3.3f, FerrariMesh,
		{ MakePaint(TEXT("Shark Blue"), 0.015f, 0.24f, 0.72f), MakePaint(TEXT("Python Green"), 0.05f, 0.44f, 0.07f), MakePaint(TEXT("Chalk"), 0.66f, 0.67f, 0.64f) });
	Add(TEXT("jesko_attack"), 2024, TEXT("Koenigsegg"), TEXT("Jesko Attack"), TEXT("HYPERCAR"), 998, 1600, 1500, 1420, 8500, 440, ENZDrivetrain::RWD, 0.0f, 9.f, 3.6f, AventadorMesh,
		{ MakePaint(TEXT("Tang Orange"), 0.92f, 0.18f, 0.015f), MakePaint(TEXT("Crystal White"), 0.90f, 0.92f, 0.94f), MakePaint(TEXT("Nordic Carbon"), 0.04f, 0.045f, 0.055f) });

	return Cars;
}
