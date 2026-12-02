using UnrealBuildTool;
using System.Collections.Generic;

public class NZDriveTarget : TargetRules
{
	public NZDriveTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("NZDrive");
	}
}
