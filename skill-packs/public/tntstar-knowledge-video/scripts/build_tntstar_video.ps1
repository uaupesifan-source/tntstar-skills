[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$HandoffDir,

    [Parameter(Mandatory = $true)]
    [string]$PersonVideo,

    [Parameter(Mandatory = $true)]
    [string]$OutputFile,

    [string]$WorkDir = "",
    [string]$VoiceName = "Microsoft Kangkang",
    [string]$VoiceoverFile = "",
    [int]$PersonStartSec = 0,
    [int]$PersonClipSec = 32,
    [int]$TotalSeconds = 180,
    [switch]$ValidateOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Resolve-RequiredPath {
    param([string]$Path, [string]$Label)
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "$Label 不存在: $Path"
    }
    return (Resolve-Path -LiteralPath $Path).Path
}

function Find-JianyingFFmpeg {
    $apps = Join-Path $env:LOCALAPPDATA "JianyingPro\Apps"
    if (-not (Test-Path -LiteralPath $apps)) {
        throw "未找到剪映 Apps 目录: $apps"
    }

    $candidate = Get-ChildItem -Directory -LiteralPath $apps |
        Sort-Object Name -Descending |
        ForEach-Object {
            $ffmpeg = Join-Path $_.FullName "ffmpeg.exe"
            if (Test-Path -LiteralPath $ffmpeg) { Get-Item -LiteralPath $ffmpeg }
        } |
        Select-Object -First 1

    if (-not $candidate) {
        throw "未在剪映安装目录找到 ffmpeg.exe"
    }
    return $candidate.FullName
}

function Invoke-FFmpeg {
    param([string[]]$Arguments)
    & $ffmpeg @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "ffmpeg 执行失败，退出码 $LASTEXITCODE"
    }
}

function Get-WavDuration {
    param([string]$Path)
    $bytes = [IO.File]::ReadAllBytes($Path)
    $offset = 12
    while ($offset -le ($bytes.Length - 8)) {
        $id = [Text.Encoding]::ASCII.GetString($bytes, $offset, 4)
        $size = [BitConverter]::ToUInt32($bytes, $offset + 4)
        if ($id -eq "data") {
            return $size / 96000.0
        }
        $offset += 8 + $size
    }
    throw "WAV 缺少 data 块: $Path"
}

$handoff = Resolve-RequiredPath -Path $HandoffDir -Label "交接包目录"
$person = Resolve-RequiredPath -Path $PersonVideo -Label "人物视频"
$scriptDirCandidate = Get-ChildItem -Directory -LiteralPath $handoff |
    Where-Object { $_.Name -like "01-*" } |
    Select-Object -First 1
if (-not $scriptDirCandidate) {
    throw "交接包缺少 01-脚本与规范目录"
}

$scriptFile = Join-Path $scriptDirCandidate.FullName "口播逐字稿.txt"
$edlFile = Join-Path $scriptDirCandidate.FullName "EDL-横屏版.csv"
$scriptFile = Resolve-RequiredPath -Path $scriptFile -Label "口播逐字稿"
$edlFile = Resolve-RequiredPath -Path $edlFile -Label "EDL"

$previsDir = Get-ChildItem -Directory -LiteralPath $handoff |
    Where-Object { $_.Name -like "06-*" } |
    Select-Object -First 1
if (-not $previsDir) {
    throw "交接包缺少 06-预演片目录"
}
$previs = Get-ChildItem -File -Recurse -LiteralPath $previsDir.FullName -Filter "*.mp4" |
    Sort-Object Length -Descending |
    Select-Object -First 1
if (-not $previs) {
    throw "未找到预演片 MP4"
}

$ffmpeg = Find-JianyingFFmpeg
$totalSeconds = [int]$TotalSeconds
$targets = @(12, 20, 26, 28, 24, 28, 20, 12, 10)
if (($targets | Measure-Object -Sum).Sum -ne $totalSeconds) {
    throw "九段时间窗合计为 180 秒，TotalSeconds 当前为 $totalSeconds"
}

$lines = Get-Content -Encoding UTF8 -LiteralPath $scriptFile
$startHeading = $lines | Select-String "【A 全片旁白" | Select-Object -First 1
$endHeading = $lines | Select-String "【B 四段人物" | Select-Object -First 1
if (-not $startHeading -or -not $endHeading) {
    throw "无法定位口播逐字稿的 A/B 段边界"
}

$startIndex = $startHeading.LineNumber
$endIndex = $endHeading.LineNumber - 2
$textLines = $lines[$startIndex..$endIndex] |
    Where-Object {
        $_.Trim() -and
        $_ -notmatch '^-+$' -and
        $_ -notmatch '^\d\d:\d\d'
    }
if ($textLines.Count -ne 26) {
    throw "预期 26 行旁白，实际读取 $($textLines.Count) 行"
}

if ($ValidateOnly) {
    [pscustomobject]@{
        Valid = $true
        Handoff = $handoff
        PersonVideo = $person
        Previs = $previs.FullName
        EDL = $edlFile
        NarrationBlocks = 9
        FFmpeg = $ffmpeg
        Voice = $VoiceName
    } | ConvertTo-Json -Depth 4
    return
}

$outputPath = [IO.Path]::GetFullPath($OutputFile)
$outputDir = Split-Path $outputPath
New-Item -ItemType Directory -Force -Path $outputDir | Out-Null

if (-not $WorkDir) {
    $WorkDir = Join-Path $outputDir ("_work_" + [IO.Path]::GetFileNameWithoutExtension($outputPath))
}
$work = [IO.Path]::GetFullPath($WorkDir)
New-Item -ItemType Directory -Force -Path $work | Out-Null
$ttsDir = Join-Path $work "tts"
New-Item -ItemType Directory -Force -Path $ttsDir | Out-Null

Add-Type -AssemblyName System.Speech
Add-Type -AssemblyName System.Drawing

$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$installedVoices = @(
    $synth.GetInstalledVoices() |
        Where-Object { $_.Enabled } |
        ForEach-Object { $_.VoiceInfo }
)
$selectedVoice = $installedVoices |
    Where-Object { $_.Name -eq $VoiceName } |
    Select-Object -First 1
if (-not $selectedVoice) {
    $selectedVoice = $installedVoices |
        Where-Object { $_.Culture.Name -eq "zh-CN" -and $_.Gender -eq "Male" } |
        Select-Object -First 1
}
if (-not $selectedVoice) {
    $selectedVoice = $installedVoices |
        Where-Object { $_.Culture.Name -eq "zh-CN" } |
        Select-Object -First 1
}
if (-not $selectedVoice) {
    $names = ($installedVoices | ForEach-Object { $_.Name }) -join ", "
    throw "没有可用的中文 SAPI 声音。已安装声音: $names"
}
$synth.SelectVoice($selectedVoice.Name)
$synth.Rate = 1
$synth.Volume = 100
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
    48000,
    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono
)

$voiceover = Join-Path $work "voiceover-$totalSeconds.wav"
if ($VoiceoverFile) {
    $providedVoice = Resolve-RequiredPath -Path $VoiceoverFile -Label "旁白音频"
    $synth.Dispose()
    Invoke-FFmpeg @(
        "-hide_banner", "-loglevel", "error", "-i", $providedVoice,
        "-af", "apad=pad_dur=$totalSeconds,atrim=duration=$totalSeconds,loudnorm=I=-16:TP=-1.5:LRA=11",
        "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", "-y", $voiceover
    )
}
else {
    $groupSizes = @(3, 3, 3, 3, 3, 3, 3, 2, 3)
    $ttsFiles = @()
    $offset = 0
    for ($i = 0; $i -lt $groupSizes.Count; $i++) {
        $size = $groupSizes[$i]
        $text = ($textLines[$offset..($offset + $size - 1)] -join "")
        $offset += $size
        $path = Join-Path $ttsDir ("segment-{0:D2}.wav" -f ($i + 1))
        $synth.SetOutputToWaveFile($path, $format)
        $synth.Speak($text)
        $synth.SetOutputToNull()
        $ttsFiles += $path
    }
    $synth.Dispose()

    $voiceFilters = @()
    $voiceLabels = @()
    for ($i = 0; $i -lt $ttsFiles.Count; $i++) {
        $duration = Get-WavDuration $ttsFiles[$i]
        $target = $targets[$i]
        $tempo = ""
        if ($duration -gt ($target - 0.25)) {
            $rate = [math]::Round($duration / ($target - 0.25), 3)
            $rate = [math]::Max(1.0, [math]::Min(1.35, $rate))
            $tempo = "atempo=$rate,"
        }
        $voiceFilters += ("[$i`:a]" + $tempo + "apad=pad_dur=$target,atrim=duration=$target[a$i]")
        $voiceLabels += "[a$i]"
    }
    $voiceFilter = ($voiceFilters -join ";") +
        ";" + ($voiceLabels -join "") +
        "concat=n=9:v=0:a=1,loudnorm=I=-16:TP=-1.5:LRA=11[out]"
    $voiceArgs = @("-hide_banner", "-loglevel", "error")
    foreach ($file in $ttsFiles) { $voiceArgs += @("-i", $file) }
    $voiceArgs += @(
        "-filter_complex", $voiceFilter,
        "-map", "[out]", "-ar", "48000", "-ac", "1",
        "-c:a", "pcm_s16le", "-y", $voiceover
    )
    Invoke-FFmpeg $voiceArgs
}

$cleanPerson = Join-Path $work "person-clean.mp4"
Invoke-FFmpeg @(
    "-hide_banner", "-loglevel", "error",
    "-ss", "$PersonStartSec", "-t", "$PersonClipSec", "-i", $person,
    "-vf", "crop=244:280:199:0,scale=520:598:flags=lanczos,fps=30",
    "-an", "-c:v", "h264_mf", "-b:v", "6M", "-quality", "90",
    "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-y", $cleanPerson
)

$maskPath = Join-Path $work "person-window-mask.png"
$mask = New-Object System.Drawing.Bitmap(
    520,
    598,
    [System.Drawing.Imaging.PixelFormat]::Format32bppArgb
)
$graphics = [System.Drawing.Graphics]::FromImage($mask)
$graphics.Clear([System.Drawing.Color]::Transparent)
$graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$maskPathShape = New-Object System.Drawing.Drawing2D.GraphicsPath
$x = 4; $y = 4; $width = 512; $height = 590; $radius = 20; $diameter = $radius * 2
$maskPathShape.AddArc($x, $y, $diameter, $diameter, 180, 90)
$maskPathShape.AddArc($x + $width - $diameter, $y, $diameter, $diameter, 270, 90)
$maskPathShape.AddArc($x + $width - $diameter, $y + $height - $diameter, $diameter, $diameter, 0, 90)
$maskPathShape.AddArc($x, $y + $height - $diameter, $diameter, $diameter, 90, 90)
$maskPathShape.CloseFigure()
$brush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::White)
$graphics.FillPath($brush, $maskPathShape)
$mask.Save($maskPath, [System.Drawing.Imaging.ImageFormat]::Png)
$brush.Dispose()
$maskPathShape.Dispose()
$graphics.Dispose()
$mask.Dispose()

$bgm = Join-Path $work "bgm-bed.wav"
Invoke-FFmpeg @(
    "-hide_banner", "-loglevel", "error",
    "-f", "lavfi",
    "-i", "aevalsrc=0.035*sin(2*PI*55*t)+0.012*sin(2*PI*110*t)+0.006*sin(2*PI*220*t):s=48000:d=$totalSeconds",
    "-af", "tremolo=f=0.9:d=0.35,lowpass=f=700,volume=0.65,afade=t=in:st=0:d=2,afade=t=out:st=$($totalSeconds-3):d=3",
    "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", "-y", $bgm
)

$loops = [math]::Max(0, [math]::Ceiling($totalSeconds / $PersonClipSec) - 1)
$renderFilter = "[0:v]fps=30,format=yuv420p[base];" +
    "[1:v]fps=30,setsar=1,setpts=PTS-STARTPTS[p];" +
    "[4:v]fps=30,format=gray[m];" +
    "[p][m]alphamerge[person];" +
    "[base][person]overlay=x=70:y=272:eof_action=repeat:format=auto[v];" +
    "[3:a]volume=0.16[bg];" +
    "[2:a][bg]amix=inputs=2:duration=first:dropout_transition=0," +
    "alimiter=limit=0.92,loudnorm=I=-16:TP=-1.5:LRA=11[a]"

Invoke-FFmpeg @(
    "-hide_banner", "-i", $previs.FullName,
    "-stream_loop", "$loops", "-i", $cleanPerson,
    "-i", $voiceover, "-i", $bgm,
    "-loop", "1", "-framerate", "30", "-i", $maskPath,
    "-filter_complex", $renderFilter,
    "-map", "[v]", "-map", "[a]", "-t", "$totalSeconds",
    "-c:v", "h264_mf", "-b:v", "12M", "-quality", "90",
    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
    "-ar", "48000", "-movflags", "+faststart", "-y", $outputPath
)

$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $outputPath).Hash
$size = (Get-Item -LiteralPath $outputPath).Length
[pscustomobject]@{
    Output = $outputPath
    DurationSeconds = $totalSeconds
    SizeBytes = $size
    SHA256 = $hash
    WorkDir = $work
} | ConvertTo-Json -Depth 3
