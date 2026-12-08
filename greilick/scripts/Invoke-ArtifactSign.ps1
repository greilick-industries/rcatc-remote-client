<#
.SYNOPSIS
    Signs files with Artifact Signing (SHA-256 digest, Microsoft's timestamp server) and records each one for
    Assert-Signed.ps1.

.DESCRIPTION
    Needs SIGNTOOL, SIGN_DLIB, SIGN_METADATA and SIGNED_LIST_FILE from Install-ArtifactSigning.ps1, and the Azure
    CLI session azure/login opened. Retries a failed signtool run twice, since the service can fail transiently;
    signing an already-signed file again only replaces its signature.

.PARAMETER Path
    The files to sign. Each must exist.
#>
param(
    [Parameter(Mandatory = $true)][string[]]$Path
)

$ErrorActionPreference = 'Stop'

foreach ($name in 'SIGNTOOL', 'SIGN_DLIB', 'SIGN_METADATA', 'SIGNED_LIST_FILE') {
    if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name))) {
        throw "$name is not set; run Install-ArtifactSigning.ps1 first."
    }
}

$files = @($Path | ForEach-Object { (Resolve-Path -LiteralPath $_).Path } | Sort-Object -Unique)
if ($files.Count -eq 0) { throw 'No files to sign.' }

$attempt = 0
while ($true) {
    $attempt++
    & $env:SIGNTOOL sign /v /fd SHA256 /tr 'http://timestamp.acs.microsoft.com' /td SHA256 `
        /dlib $env:SIGN_DLIB /dmdf $env:SIGN_METADATA @files
    if ($LASTEXITCODE -eq 0) { break }
    if ($attempt -ge 3) { throw "signtool failed $attempt times (exit code $LASTEXITCODE)." }
    Write-Host "signtool exit code $LASTEXITCODE; retrying in 20 s (attempt $attempt of 3)."
    Start-Sleep -Seconds 20
}

$files | Add-Content -LiteralPath $env:SIGNED_LIST_FILE -Encoding utf8
foreach ($f in $files) { Write-Host "Signed: $f" }
