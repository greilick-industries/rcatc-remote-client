<#
.SYNOPSIS
    Installs Microsoft's Artifact Signing (formerly Trusted Signing) client and writes its metadata file, for
    greilick-windows.yml.

.DESCRIPTION
    Downloads Microsoft.ArtifactSigning.Client from nuget.org at a pinned version, checks its SHA-256, and extracts
    it. The package carries both pieces signing needs: signtool.exe (bin\<sdk>\x64) and the dlib signtool loads to
    reach the service (bin\x64\Azure.CodeSigning.Dlib.dll). The dlib needs the .NET 10 runtime, which the workflow
    installs with actions/setup-dotnet before this runs.

    The metadata file holds no credential. The dlib signs in through DefaultAzureCredential; every credential type
    but AzureCliCredential is excluded, so it uses only the session azure/login opened by OIDC and fails, rather
    than trying another identity, when that session is missing. Same list as RCATC.Services'
    tools/code-signing/Write-SigningConfig.ps1.

    Reads SIGNING_ENDPOINT, SIGNING_ACCOUNT_NAME and SIGNING_PROFILE_NAME (the code-signing environment's
    variables) and fails if any is empty. Writes SIGNTOOL, SIGN_DLIB, SIGN_METADATA and SIGNED_LIST_FILE to
    $env:GITHUB_ENV; Invoke-ArtifactSign.ps1 and Assert-Signed.ps1 read them.

    Version pinned: 1.0.151 (2026-11-03). Its nuget.org catalog SHA-512 is
    BvPApD/Bxbzj2uf8qBYJ0wPoZYvAySHfrsIMZ2JkMQXy7NdTbQ81Gs71A0n/tOYOIWk3xpKY3YVZ1VtH0jcZhQ==, which matches the
    SHA-256 below. Usage follows the package's docs/README.md.

.PARAMETER OutDir
    Where to put the client, the metadata file and the list of signed files; the workflow passes $RUNNER_TEMP.
#>
param(
    [Parameter(Mandatory = $true)][string]$OutDir
)

$ErrorActionPreference = 'Stop'

$Version = '1.0.151'
$Sha256 = '35375a4bc4e1102da729fc3d8d9925f774c3baae6b8b7ff6398d948ca9ab0d8a'

$missing = @('SIGNING_ENDPOINT', 'SIGNING_ACCOUNT_NAME', 'SIGNING_PROFILE_NAME') |
    Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_)) }
if ($missing) {
    throw "The code-signing environment variable(s) $($missing -join ', ') are empty; set them on the code-signing environment."
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$root = (Resolve-Path -LiteralPath $OutDir).Path
$nupkg = Join-Path $root "microsoft.artifactsigning.client.$Version.nupkg"
$clientDir = Join-Path $root 'artifact-signing-client'

$url = "https://api.nuget.org/v3-flatcontainer/microsoft.artifactsigning.client/$Version/microsoft.artifactsigning.client.$Version.nupkg"
Invoke-WebRequest -Uri $url -OutFile $nupkg
$actual = (Get-FileHash -LiteralPath $nupkg -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -ne $Sha256) {
    throw "Microsoft.ArtifactSigning.Client $Version has SHA-256 $actual; expected $Sha256."
}

if (Test-Path -LiteralPath $clientDir) { Remove-Item -LiteralPath $clientDir -Recurse -Force }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::ExtractToDirectory($nupkg, $clientDir)

$signtool = @(Get-ChildItem -LiteralPath (Join-Path $clientDir 'bin') -Recurse -File -Filter 'signtool.exe' |
    Where-Object { $_.Directory.Name -eq 'x64' })
if ($signtool.Count -ne 1) { throw "Expected one x64 signtool.exe in the client package; found $($signtool.Count)." }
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
