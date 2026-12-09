<#
.SYNOPSIS
    Fails unless every file this run signed carries a valid, timestamped Authenticode signature from our publisher
    (KICKOFF RRC-WIN1, ruling 8).

.DESCRIPTION
    Reads the list Invoke-ArtifactSign.ps1 kept in $env:SIGNED_LIST_FILE. For each file: Get-AuthenticodeSignature
    must report Valid, the signer certificate's subject common name must be $ExpectedPublisher, and the signature
    must carry a timestamp. The files named in -Require must be on the list, so a skipped signing step cannot pass
    as "nothing to check". Every failure is collected and reported in one message.

.PARAMETER Require
    Files that must have been signed (the final .exe and .msi, the app exe, librustdesk.dll).

.PARAMETER ExpectedPublisher
    The signer's common name.
#>
param(
    [Parameter(Mandatory = $true)][string[]]$Require,
    [string]$ExpectedPublisher = 'Greilick Industries LLC'
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($env:SIGNED_LIST_FILE) -or -not (Test-Path -LiteralPath $env:SIGNED_LIST_FILE)) {
    throw 'SIGNED_LIST_FILE is missing; nothing was signed.'
}
$signed = @(Get-Content -LiteralPath $env:SIGNED_LIST_FILE | Where-Object { $_.Trim() } | Sort-Object -Unique)
if ($signed.Count -eq 0) { throw 'The signed-file list is empty; nothing was signed.' }

$failures = @()
foreach ($r in $Require) {
    $full = if (Test-Path -LiteralPath $r) { (Resolve-Path -LiteralPath $r).Path } else { $r }
    if ($signed -notcontains $full) { $failures += "$r was never signed." }
}

foreach ($f in $signed) {
    if (-not (Test-Path -LiteralPath $f -PathType Leaf)) { $failures += "$f was signed but is gone."; continue }
    $sig = Get-AuthenticodeSignature -LiteralPath $f
    if ($sig.Status -ne 'Valid') {
        $failures += "$f is not validly signed: $($sig.Status) ($($sig.StatusMessage))."
        continue
    }
    $cn = $sig.SignerCertificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false)
    if ($cn -ne $ExpectedPublisher) {
        $failures += "$f is signed by '$cn' ($($sig.SignerCertificate.Subject)); expected '$ExpectedPublisher'."
        continue
    }
    if ($null -eq $sig.TimeStamperCertificate) {
        $failures += "$f is signed but not timestamped."
        continue
    }
    Write-Host "Valid, signed by $cn, timestamped: $f"
}

if ($failures.Count -gt 0) { throw ($failures -join [Environment]::NewLine) }
Write-Host "$($signed.Count) signed file(s) verified."
