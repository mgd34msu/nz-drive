using UnrealBuildTool;

public class NZDrive : ModuleRules
{
	public NZDrive(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PublicIncludePaths.Add(ModuleDirectory);

		PublicDependencyModuleNames.AddRange(new string[]
		{
			"Core",
			"CoreUObject",
			"Engine",
			"InputCore",
			"EnhancedInput",
			"ChaosVehicles",
			"PhysicsCore",
			"Landscape",
			"ImageWrapper",
			"Json",
			"JsonUtilities",
			"UMG",
			"Slate",
			"SlateCore",
			"AudioMixer"
		});

		// world streaming (NZStreamingLibrary): HLOD layer asset creation
		PrivateDependencyModuleNames.Add("AssetRegistry");

		// vegetation (NZVegetationLibrary): static Nanite assemblies from Megaplants, grass types
		PrivateDependencyModuleNames.AddRange(new string[] { "MeshDescription", "StaticMeshDescription" });
	}
}
