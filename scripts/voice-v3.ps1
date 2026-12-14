param(
    [Parameter(Mandatory=$true)][string]$CuePath,
    [Parameter(Mandatory=$true)][string]$AudioDir,
    [string]$Voice = 'Microsoft Yaoyao',
    [int]$Rate = 2
)
$ErrorActionPreference = 'Stop'
$cues = @(Get-Content -LiteralPath $CuePath -Raw -Encoding UTF8 | ConvertFrom-Json)
New-Item -ItemType Directory -Force -Path $AudioDir | Out-Null
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SelectVoice($Voice)
$synth.Rate = $Rate
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(24000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$items = New-Object 'System.Collections.Generic.List[object]'
try {
    for ($i=0; $i -lt $cues.Count; $i++) {
        $cue = $cues[$i]
        $file = 'cue-{0:D3}.wav' -f ($i+1)
        # One continuous synthesis call per authored cue preserves sentence intonation.
        $spoken = if ($cue.spoken) { [string]$cue.spoken } else { [string]$cue.text }
        $synth.SetOutputToWaveFile((Join-Path $AudioDir $file), $format)
        $synth.Speak($spoken)
        $synth.SetOutputToNull()
        $items.Add([pscustomobject]@{
            index=($i+1);start=$cue.start;end=$cue.end;text=$cue.text;spoken=$spoken;file=$file
            chineseChars=[regex]::Matches($spoken,'[\u3400-\u9fff]').Count
        })
    }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { $cueHash = [BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($CuePath))).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
    [pscustomobject]@{version=3;voice=$Voice;rate=$Rate;cueSha256=$cueHash;cues=$items} |
        ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $AudioDir 'raw.json') -Encoding utf8
} finally { $synth.Dispose() }
