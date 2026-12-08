<#
.SYNOPSIS
    Lists every PE file in the unpacked client folder with its origin, and returns the ones this run compiled from
    source, which are the ones we sign (KICKOFF RRC-WIN1, ruling 7).

.DESCRIPTION
    A file is PE when it starts with "MZ", whatever its extension. Each one is classified:

      built here  - the app exe (rustdesk.exe renamed to <appname>.exe), librustdesk.dll and
                    dylib_virtual_display.dll (cargo), the Flutter plugin DLLs (*_plugin.dll, compiled from the
                    plugins' C++ source by the Flutter build), printer_driver_adapter.dll (this repo's
                    printer-adapter/, built by cargo) and WindowInjection.dll (built from rustdesk-org's
                    RustDeskTempTopMostWindow source by this workflow's build-topmostwindow job). Signed.
      downloaded  - flutter_windows.dll (rustdesk/engine's prebuilt Flutter engine), everything under
                    usbmmidd_v2\ (rustdesk-org/rdev release) and drivers\ (rustdesk/hbb_common release). Never
                    signed.

    Any other PE file fails the step: it is either a new prebuilt binary or a new build output, and James rules
    on which before it is signed or shipped. A "built here" file that already carries a signature also fails,
    since that means it was not built here.

    The full inventory, with each file's current signature, goes to the log and the job summary.

.PARAMETER PackageDir
    The folder build.py produced (./rustdesk in the workflow).

.PARAMETER AppExe
    The app exe's file name after the rename, e.g. RapidChangeRemoteSupport.exe.

.OUTPUTS
    The full paths of the files to sign.
#>
param(
    [Parameter(Mandatory = $true)][string]$PackageDir,
    [Parameter(Mandatory = $true)][string]$AppExe
)

$ErrorActionPreference = 'Stop'

$root = (Resolve-Path -LiteralPath $PackageDir).Path
$builtNames = @($AppExe, 'librustdesk.dll', 'dylib_virtual_display.dll', 'printer_driver_adapter.dll', 'WindowInjection.dll')
$downloadedNames = @('flutter_windows.dll')
$downloadedDirs = @('usbmmidd_v2', 'drivers')
$requiredBuilt = @($AppExe, 'librustdesk.dll')

function Test-Pe([string]$path) {
    $fs = [System.IO.File]::OpenRead($path)
    try {
        $b = New-Object byte[] 2
        return ($fs.Read($b, 0, 2) -eq 2 -and $b[0] -eq 0x4D -and $b[1] -eq 0x5A)
    } finally { $fs.Dispose() }
}

$rows = @()
$toSign = @()
$problems = @()
foreach ($file in Get-ChildItem -LiteralPath $root -Recurse -File) {
    if (-not (Test-Pe $file.FullName)) { continue }
    $rel = $file.FullName.Substring($root.Length + 1)
    $top = $rel.Split([System.IO.Path]::DirectorySeparatorChar)[0]
    $isTopLevel = ($rel -eq $file.Name)
    $sig = Get-AuthenticodeSignature -LiteralPath $file.FullName
    $signer = if ($sig.SignerCertificate) {
        $sig.SignerCertificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false)
    } else { '' }
    $sigText = if ($sig.Status -eq 'NotSigned') { 'not signed' } else { "$($sig.Status) $signer".Trim() }

    if ($isTopLevel -and ($builtNames -contains $file.Name -or $file.Name -like '*_plugin.dll')) {
        $origin = 'built here'
        if ($null -ne $sig.SignerCertificate) {
            $problems += "$rel should have been built by this run but already carries a signature ($sigText)."
        } else {
            $toSign += $file.FullName
        }
    } elseif (($isTopLevel -and $downloadedNames -contains $file.Name) -or (-not $isTopLevel -and $downloadedDirs -contains $top)) {
        $origin = 'downloaded'
    } else {
        $origin = 'UNCLASSIFIED'
        $problems += "$rel is a PE file this workflow does not know ($sigText). Rule whether it is built here or downloaded, then add it to greilick/scripts/Get-PackageSignList.ps1."
    }
    $rows += [pscustomobject]@{ File = $rel; Origin = $origin; Signature = $sigText }
}

foreach ($name in $requiredBuilt) {
    if (-not (Test-Path -LiteralPath (Join-Path $root $name) -PathType Leaf)) {
        $problems += "$name is missing from $PackageDir."
    }
}

$table = $rows | Sort-Object Origin, File | Format-Table -AutoSize | Out-String -Width 200
Write-Host $table
if ($env:GITHUB_STEP_SUMMARY) {
    $md = @('### PE files in the client package', '', '| File | Origin | Signature before signing |', '|---|---|---|')
    $md += $rows | Sort-Object Origin, File | ForEach-Object { "| ``$($_.File)`` | $($_.Origin) | $($_.Signature) |" }
    $md | Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Encoding utf8
}

if ($problems.Count -gt 0) { throw ($problems -join [Environment]::NewLine) }
$toSign
