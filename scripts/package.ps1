$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$destination = Join-Path $root 'EdgeSolder_交付包.zip'
$names = @('EdgeSolder_Sim.html','README.md','PROGRESS.md','build.ps1','test.ps1','src','lib','scripts','deliverables')
$items = $names | ForEach-Object { Join-Path $root $_ }
foreach ($item in $items) { if (!(Test-Path -LiteralPath $item)) { throw "Missing package input: $item" } }
Compress-Archive -LiteralPath $items -DestinationPath $destination -CompressionLevel Optimal -Force
Write-Host "Package created: $destination"
