param(
    [string]$PlanPath = (Join-Path $PSScriptRoot 'narrate-rework-v2.json'),
    [string]$AudioDir = (Join-Path (Split-Path -Parent $PSScriptRoot) 'scratch\rework-v2\audio')
)
$ErrorActionPreference = 'Stop'
$plan = Get-Content -LiteralPath $PlanPath -Raw -Encoding UTF8 | ConvertFrom-Json
New-Item -ItemType Directory -Force -Path $AudioDir | Out-Null
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SelectVoice($plan.voice)
$synth.Rate = [int]$plan.rate
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(24000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$all = New-Object 'System.Collections.Generic.List[object]'
try {
    foreach ($segment in $plan.segments) {
        $parts = New-Object 'System.Collections.Generic.List[string]'
        $pending = ''
        foreach ($m in [regex]::Matches($segment.text, '[^，。！？；]+[，。！？；]?')) {
            $phrase = $m.Value.Trim()
            if (($pending.Length + $phrase.Length) -gt 30 -and $pending) {
                $parts.Add($pending)
                $pending = ''
            }
            $pending += $phrase
            if ($pending.Length -ge 12 -and $pending -match '[。！？；]$') {
                $parts.Add($pending)
                $pending = ''
            }
        }
        if ($pending) { $parts.Add($pending) }
        $items = New-Object 'System.Collections.Generic.List[object]'
        for ($i=0; $i -lt $parts.Count; $i++) {
            $file = '{0:D2}-{1}-{2:D2}.wav' -f ([int]$segment.step),$segment.id,($i+1)
            $synth.SetOutputToWaveFile((Join-Path $AudioDir $file), $format)
            $synth.Speak($parts[$i])
            $synth.SetOutputToNull()
            $items.Add([pscustomobject]@{text=$parts[$i];file=$file})
        }
        $all.Add([pscustomobject]@{id=$segment.id;step=$segment.step;title=$segment.title;parts=$items})
        Write-Output ('Prepared step {0}: {1} phrases' -f $segment.step,$parts.Count)
    }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { $planHash = [BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($PlanPath))).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
    [pscustomobject]@{
        version=2;voice=$plan.voice;rate=$plan.rate
        planSha256=$planHash
        segments=$all
    } | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $AudioDir 'narration-raw.json') -Encoding utf8
} finally { $synth.Dispose() }
