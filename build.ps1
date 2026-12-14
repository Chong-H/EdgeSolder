# Build: inline three.js into a single offline HTML
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$tpl  = [IO.File]::ReadAllText("$root\src\app.html", [Text.Encoding]::UTF8)
$lib  = [IO.File]::ReadAllText("$root\lib\three.module.min.js", [Text.Encoding]::UTF8)
$lib  = $lib -replace '</script', '<\/script'
$out  = $tpl.Replace('/*__THREE_SRC__*/', $lib)
[IO.File]::WriteAllText("$root\EdgeSolder_Sim.html", $out, (New-Object Text.UTF8Encoding $false))
Write-Host "Built EdgeSolder_Sim.html ($([math]::Round($out.Length/1KB)) KB)"

