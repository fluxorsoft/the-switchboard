# Windows only, behind an antivirus or proxy that inspects TLS: export the machine's trusted root certificates
# (which include the antivirus or proxy root) to one PEM file, then set EXTRA_CA_FILE in .env to its path.
#   powershell -ExecutionPolicy Bypass -File scripts\export-windows-roots.ps1
param([string]$Out = "$PSScriptRoot\..\certs\windows-roots.pem")
New-Item -ItemType Directory -Force (Split-Path $Out) | Out-Null
$pem = foreach ($store in 'Cert:\LocalMachine\Root', 'Cert:\CurrentUser\Root') {
  foreach ($c in Get-ChildItem $store) {
    "-----BEGIN CERTIFICATE-----"
    [Convert]::ToBase64String($c.RawData, 'InsertLineBreaks')
    "-----END CERTIFICATE-----"
  }
}
[IO.File]::WriteAllLines((Resolve-Path (Split-Path $Out)).Path + "\" + (Split-Path $Out -Leaf), $pem)
Write-Host "wrote $Out"
