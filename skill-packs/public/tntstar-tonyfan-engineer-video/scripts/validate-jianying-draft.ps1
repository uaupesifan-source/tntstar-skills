param(
  [Parameter(Mandatory = $true)]
  [string]$DraftDir
)

$ErrorActionPreference = "Stop"
$jsonPath = Join-Path $DraftDir "draft_content.json"
if (-not (Test-Path -LiteralPath $jsonPath)) {
  throw "draft_content.json 不存在: $jsonPath"
}

$draft = Get-Content -Raw -LiteralPath $jsonPath | ConvertFrom-Json
$tracks = @($draft.tracks)
$groups = [ordered]@{
  video = @()
  audio = @()
  text = @()
  other = @()
}

foreach ($track in $tracks) {
  $count = @($track.segments).Count
  if ($groups.Contains($track.type)) {
    $groups[$track.type] += $count
  }
  else {
    $groups.other += $count
  }
}

[ordered]@{
  draft = (Split-Path -Leaf $DraftDir)
  durationUs = $draft.duration
  width = $draft.canvas_config.width
  height = $draft.canvas_config.height
  trackCount = $tracks.Count
  videoTrackSegmentCounts = @($groups.video)
  audioTrackSegmentCounts = @($groups.audio)
  textTrackSegmentCounts = @($groups.text)
  otherTrackSegmentCounts = @($groups.other)
  markerCount = if ($null -eq $draft.time_marks) { 0 } else { @($draft.time_marks).Count }
  hasReadableJson = $true
} | ConvertTo-Json -Depth 6
