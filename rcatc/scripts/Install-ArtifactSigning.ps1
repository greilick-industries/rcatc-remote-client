<#
.SYNOPSIS
    Installs Microsoft's Artifact Signing (formerly Trusted Signing) client and writes its metadata file, for
    rcatc-windows.yml.

.DESCRIPTION
    Downloads two packages from nuget.org, each at a pinned version with a pinned SHA-256, and extracts each into its
    own folder under OutDir:
      - Microsoft.Windows.SDK.BuildTools -> windows-sdk-buildtools: signtool.exe (bin\<sdk>\x64). Taken from this
        package, not the runner image's Windows Kits folder, so a runner-image change can't move or remove it.
      - Microsoft.ArtifactSigning.Client -> artifact-signing-client: only the dlib signtool loads to reach the
        service (bin\x64\Azure.CodeSigning.Dlib.dll). It carries no signtool.exe.
    The dlib needs the .NET 10 runtime, which the workflow installs with actions/setup-dotnet before this runs.

    The metadata file holds no credential. The dlib signs in through DefaultAzureCredential; every credential type
    but AzureCliCredential is excluded, so it uses only the session azure/login opened by OIDC and fails, rather
    than trying another identity, when that session is missing. Same list as RCATC.Services'
    tools/code-signing/Write-SigningConfig.ps1.

    Reads SIGNING_ENDPOINT, SIGNING_ACCOUNT_NAME and SIGNING_PROFILE_NAME (the code-signing environment's
    variables) and fails if any is empty. Writes SIGNTOOL, SIGN_DLIB, SIGN_METADATA and SIGNED_LIST_FILE to
    $env:GITHUB_ENV; Invoke-ArtifactSign.ps1 and Assert-Signed.ps1 read them.

    Pinned: Microsoft.ArtifactSigning.Client 1.0.151 (2026-11-03). Its nuget.org catalog SHA-512 is
    BvPApD/Bxbzj2uf8qBYJ0wPoZYvAySHfrsIMZ2JkMQXy7NdTbQ81Gs71A0n/tOYOIWk3xpKY3YVZ1VtH0jcZhQ==, which matches the
    SHA-256 below. Usage follows the package's docs/README.md.

    Pinned: Microsoft.Windows.SDK.BuildTools 10.0.28000.3231 (published 2026-12-01, latest stable then; SignTool
    10.0.28000.3231). Its nuget.org catalog SHA-512 is
    fjJ0UNwTSh+NLxbmmwEaTjU/cN+FYxR0XanWqGZ5X1IDv0B3MzXiIU/EFTPyb3zq7GLHuGuHV2CzAHBDEg09Nw==, which matches the
    SHA-256 below. Microsoft's minimum SignTool for /dlib signing with Artifact Signing is 10.0.2261.755 (the 20348
    SDK's is not supported); see "Set up signing integrations to use Artifact Signing" on Microsoft Learn.

.PARAMETER OutDir
    Where to put the client, the metadata file and the list of signed files; the workflow passes $RUNNER_TEMP.
#>
param(
    [Parameter(Mandatory = $true)][string]$OutDir
)

$ErrorActionPreference = 'Stop'

$Packages = @(
    @{ Id = 'microsoft.artifactsigning.client'; Version = '1.0.151'; Dir = 'artifact-signing-client'
       Sha256 = '35375a4bc4e1102da729fc3d8d9925f774c3baae6b8b7ff6398d948ca9ab0d8a' }
    @{ Id = 'microsoft.windows.sdk.buildtools'; Version = '10.0.28000.3231'; Dir = 'windows-sdk-buildtools'
       Sha256 = '8a4264ae5b6294fbe74718f954fe276a5ee88c0df2b2483a6e5f53ce2be963d0' }
)
$Version = $Packages[0].Version

$missing = @('SIGNING_ENDPOINT', 'SIGNING_ACCOUNT_NAME', 'SIGNING_PROFILE_NAME') |
    Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_)) }
if ($missing) {
    throw "The code-signing environment variable(s) $($missing -join ', ') are empty; set them on the code-signing environment."
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$root = (Resolve-Path -LiteralPath $OutDir).Path
Add-Type -AssemblyName System.IO.Compression.FileSystem
foreach ($p in $Packages) {
    $nupkg = Join-Path $root "$($p.Id).$($p.Version).nupkg"
    $url = "https://api.nuget.org/v3-flatcontainer/$($p.Id)/$($p.Version)/$($p.Id).$($p.Version).nupkg"
    Invoke-WebRequest -Uri $url -OutFile $nupkg
    $actual = (Get-FileHash -LiteralPath $nupkg -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $p.Sha256) {
        throw "$($p.Id) $($p.Version) has SHA-256 $actual; expected $($p.Sha256)."
    }
    $dir = Join-Path $root $p.Dir
    if (Test-Path -LiteralPath $dir) { Remove-Item -LiteralPath $dir -Recurse -Force }
    [System.IO.Compression.ZipFile]::ExtractToDirectory($nupkg, $dir)
}
$clientDir = Join-Path $root $Packages[0].Dir
$sdkDir = Join-Path $root $Packages[1].Dir

$signtool = @(Get-ChildItem -LiteralPath (Join-Path $sdkDir 'bin') -Recurse -File -Filter 'signtool.exe' |
    Where-Object { $_.Directory.Name -eq 'x64' })
if ($signtool.Count -ne 1) { throw "Expected one x64 signtool.exe in the Windows SDK BuildTools package; found $($signtool.Count)." }
$dlib = Join-Path $clientDir 'bin\x64\Azure.CodeSigning.Dlib.dll'
if (-not (Test-Path -LiteralPath $dlib -PathType Leaf)) { throw "The client package has no bin\x64\Azure.CodeSigning.Dlib.dll." }

$metadata = [ordered]@{
    Endpoint               = $env:SIGNING_ENDPOINT
    CodeSigningAccountName = $env:SIGNING_ACCOUNT_NAME
    CertificateProfileName = $env:SIGNING_PROFILE_NAME
    ExcludeCredentials     = @(
        'EnvironmentCredential', 'WorkloadIdentityCredential', 'ManagedIdentityCredential',
        'SharedTokenCacheCredential', 'VisualStudioCredential', 'VisualStudioCodeCredential',
        'AzurePowerShellCredential', 'AzureDeveloperCliCredential', 'InteractiveBrowserCredential'
    )
}
$metadataFile = Join-Path $root 'artifact-signing-metadata.json'
# No byte-order mark: the dlib parses the file's raw bytes as JSON.
[System.IO.File]::WriteAllText($metadataFile, ($metadata | ConvertTo-Json))

$signedList = Join-Path $root 'signed-files.txt'
if (Test-Path -LiteralPath $signedList) { Remove-Item -LiteralPath $signedList -Force }
New-Item -ItemType File -Path $signedList | Out-Null

$vars = @(
    "SIGNTOOL=$($signtool[0].FullName)"
    "SIGN_DLIB=$dlib"
    "SIGN_METADATA=$metadataFile"
    "SIGNED_LIST_FILE=$signedList"
)
if ($env:GITHUB_ENV) {
    $vars | Add-Content -LiteralPath $env:GITHUB_ENV -Encoding utf8
} else {
    $vars
}
Write-Host "Artifact Signing client $Version ready: account '$($env:SIGNING_ACCOUNT_NAME)', profile '$($env:SIGNING_PROFILE_NAME)'."
