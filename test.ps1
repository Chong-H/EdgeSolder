param([switch]$Full)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $root 'build.ps1')
# Prefer an existing Playwright installation; Codex desktop bundles it as well.
& node -e "try { require.resolve('playwright') } catch { process.exit(1) }" | Out-Null
if ($LASTEXITCODE -ne 0) {
    $runtime = Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' -ErrorAction SilentlyContinue | Sort-Object Version -Descending | ForEach-Object { Join-Path $_.InstallLocation 'dependencies\node\node_modules' } | Where-Object { Test-Path -LiteralPath (Join-Path $_ 'playwright') } | Select-Object -First 1
    if (!$runtime) { throw 'Playwright is required. Run npm install --no-save playwright, then retry.' }
    $env:NODE_PATH = $runtime
}
$argsForNode = @((Join-Path $root 'scripts\verify.cjs'))
if ($Full) { $argsForNode += '--full' }
& node @argsForNode
if ($LASTEXITCODE -ne 0) { throw "Browser verification failed (exit $LASTEXITCODE)." }
