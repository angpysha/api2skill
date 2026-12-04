using System.Runtime.CompilerServices;

namespace Api2Skill.Tests;

/// <summary>
/// Removes the MSBuild variables that <c>dotnet test</c> puts into the test host's
/// environment, before any test starts a child <c>dotnet</c> process.
///
/// <c>dotnet test</c> runs under the SDK that this repo's <c>global.json</c> selects (10.0.x)
/// and exports <c>MSBuildExtensionsPath</c>, <c>MSBuildSDKsPath</c> and <c>MSBUILD_EXE_PATH</c>
/// pointing into that SDK. The integration tests run <c>dotnet run scripts/call.cs</c> from a
/// skill under the temp directory, where no <c>global.json</c> applies, so the muxer picks the
/// newest installed SDK. On a machine that also has a newer SDK (the GitHub ubuntu-26.04 image
/// ships .NET 11), the file-based app targets net11.0 but the inherited variables still load
/// MSBuild targets from the 10.0 SDK, and every build fails with NETSDK1045. Real users never
/// have these variables set, so the generated dispatchers are not affected.
/// </summary>
internal static class ChildProcessEnvironment
{
    private static readonly string[] SdkPinnedVariables =
    [
        "MSBuildExtensionsPath",
        "MSBuildSDKsPath",
        "MSBUILD_EXE_PATH",
        "MSBuildLoadMicrosoftTargetsReadOnly",
    ];

    [ModuleInitializer]
    internal static void ClearSdkPinnedVariables()
    {
        foreach (var name in SdkPinnedVariables)
        {
            Environment.SetEnvironmentVariable(name, null);
        }
    }
}
