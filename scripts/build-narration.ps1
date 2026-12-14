param([switch]$SkipResults, [int]$Rate = 0)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$content = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'presentation-content.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$audioDir = Join-Path $root 'scratch\video-build\audio'
New-Item -ItemType Directory -Force -Path $audioDir | Out-Null
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SelectVoice('Microsoft Huihui Desktop')
$synth.Rate = $Rate
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(24000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
try {
 for ($i=0; $i -lt $content.slides.Count; $i++) {
  if ($SkipResults -and $i -eq 7) { continue }
  $d = $content.slides[$i]
  $parts = New-Object 'System.Collections.Generic.List[string]'
  $pending = ''
  foreach ($m in [regex]::Matches($d.script, '[^，。！？；]+[，。！？；]?')) {
   $phrase = $m.Value.Trim()
   if (($pending.Length + $phrase.Length) -gt 42 -and $pending) { $parts.Add($pending); $pending = '' }
   $pending += $phrase
   if ($pending.Length -ge 20 -and $pending -match '[。！？；]$') { $parts.Add($pending); $pending = '' }
  }
  if ($pending) { $parts.Add($pending) }
  $segments = New-Object 'System.Collections.Generic.List[object]'
  for ($j=0; $j -lt $parts.Count; $j++) {
   $file = 'slide-{0:D2}-{1:D3}.wav' -f ($i+1),($j+1)
   $target = Join-Path $audioDir $file
   $synth.SetOutputToWaveFile($target, $format)
   $synth.Speak($parts[$j])
   $synth.SetOutputToNull()
   $segments.Add([pscustomobject]@{text=$parts[$j];file=$file})
  }
  [pscustomobject]@{slide=($i+1);title=$d.title;voice='Microsoft Huihui Desktop';rate=$Rate;segments=$segments} |
   ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $audioDir ('slide-{0:D2}.json' -f ($i+1))) -Encoding utf8
  Write-Output ('Narrated slide {0}: {1} phrases' -f ($i+1),$parts.Count)
 }
} finally { $synth.Dispose() }
