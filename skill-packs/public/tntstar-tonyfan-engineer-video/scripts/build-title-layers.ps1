param(
  [Parameter(Mandatory = $true)]
  [string]$EdlPath,
  [Parameter(Mandatory = $true)]
  [string]$OutputDirectory,
  [string]$FontFamily = "Microsoft YaHei UI"
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null

$width = 1920
$height = 1080
$background = New-Object System.Drawing.Bitmap($width, $height)
$graphics = [System.Drawing.Graphics]::FromImage($background)
$graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$rect = New-Object System.Drawing.Rectangle(0, 0, $width, $height)
$gradient = New-Object System.Drawing.Drawing2D.LinearGradientBrush(
  $rect,
  [System.Drawing.Color]::FromArgb(255, 4, 10, 9),
  [System.Drawing.Color]::FromArgb(255, 9, 24, 23),
  25
)
$graphics.FillRectangle($gradient, $rect)

$gridPen = New-Object System.Drawing.Pen(
  [System.Drawing.Color]::FromArgb(18, 116, 188, 140),
  1
)
for ($x = 0; $x -le $width; $x += 80) {
  $graphics.DrawLine($gridPen, $x, 0, $x, $height)
}
for ($y = 0; $y -le $height; $y += 80) {
  $graphics.DrawLine($gridPen, 0, $y, $width, $y)
}

$greenBrush = New-Object System.Drawing.SolidBrush(
  [System.Drawing.Color]::FromArgb(235, 117, 203, 118)
)
$graphics.FillRectangle($greenBrush, 0, 0, 10, $height)
$linePen = New-Object System.Drawing.Pen(
  [System.Drawing.Color]::FromArgb(45, 170, 225, 200),
  2
)
$graphics.DrawLine($linePen, 70, 1020, 1850, 1020)
$background.Save(
  (Join-Path $OutputDirectory "TNTSTAR-base-1920x1080.png"),
  [System.Drawing.Imaging.ImageFormat]::Png
)
$graphics.Dispose()
$background.Dispose()

$rows = Import-Csv -LiteralPath $EdlPath
foreach ($row in $rows) {
  $number = [int]$row."序号"
  $bitmap = New-Object System.Drawing.Bitmap(
    $width,
    $height,
    [System.Drawing.Imaging.PixelFormat]::Format32bppArgb
  )
  $titleGraphics = [System.Drawing.Graphics]::FromImage($bitmap)
  $titleGraphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
  $titleGraphics.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit

  $brandFont = New-Object System.Drawing.Font(
    $FontFamily,
    22,
    [System.Drawing.FontStyle]::Bold,
    [System.Drawing.GraphicsUnit]::Pixel
  )
  $metaFont = New-Object System.Drawing.Font(
    $FontFamily,
    18,
    [System.Drawing.FontStyle]::Regular,
    [System.Drawing.GraphicsUnit]::Pixel
  )
  $titleFont = New-Object System.Drawing.Font(
    $FontFamily,
    64,
    [System.Drawing.FontStyle]::Bold,
    [System.Drawing.GraphicsUnit]::Pixel
  )
  $pointFont = New-Object System.Drawing.Font(
    $FontFamily,
    26,
    [System.Drawing.FontStyle]::Regular,
    [System.Drawing.GraphicsUnit]::Pixel
  )
  $white = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::White)
  $green = New-Object System.Drawing.SolidBrush(
    [System.Drawing.Color]::FromArgb(255, 117, 203, 118)
  )
  $muted = New-Object System.Drawing.SolidBrush(
    [System.Drawing.Color]::FromArgb(220, 186, 209, 203)
  )
  $barPen = New-Object System.Drawing.Pen(
    [System.Drawing.Color]::FromArgb(255, 117, 203, 118),
    6
  )

  $titleGraphics.DrawString("TNTSTAR  /  工程师交付实录", $brandFont, $green, 70, 36)
  $titleGraphics.DrawString(
    ("镜 {0:00} · {1}" -f $number, $row."剪辑备注"),
    $metaFont,
    $muted,
    70,
    78
  )
  $hook = $row."屏幕钩子" -replace "/", "`n"
  $titleGraphics.DrawString(
    $hook,
    $titleFont,
    $white,
    (New-Object System.Drawing.RectangleF(70, 120, 1500, 160))
  )
  $titleGraphics.DrawString(
    $row."要点行",
    $pointFont,
    $muted,
    (New-Object System.Drawing.RectangleF(74, 232, 1500, 50))
  )
  $titleGraphics.DrawLine($barPen, 70, 305, 190, 305)

  $file = Join-Path $OutputDirectory ("title-{0:00}.png" -f $number)
  $bitmap.Save($file, [System.Drawing.Imaging.ImageFormat]::Png)

  $titleGraphics.Dispose()
  $bitmap.Dispose()
  $brandFont.Dispose()
  $metaFont.Dispose()
  $titleFont.Dispose()
  $pointFont.Dispose()
  $white.Dispose()
  $green.Dispose()
  $muted.Dispose()
  $barPen.Dispose()
}

Write-Output "已生成品牌底板与 $($rows.Count) 张标题层：$OutputDirectory"
