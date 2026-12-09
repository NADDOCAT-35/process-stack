# 功能：把 md 里第 N 个 mermaid 块渲染成 PNG（调 mmdc）
# 依赖：mmdc（`pnpm add -g @mermaid-js/mermaid-cli`），以及一个可用的 Chrome；
#       环境变量：MMDC=mmdc.cmd 路径｜NODE_BIN=node 所在目录｜PUPPETEER_CONFIG=puppeteer.json｜OUT_DIR=输出目录
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File render-mermaid.ps1 <md路径> [-Block 1] [-Out png路径]
param(
  [Parameter(Mandatory=$true)][string]$Path,
  [int]$Block = 1,
  [string]$Out = "",
  [int]$Width = 1600,
  [switch]$Check
)
$ErrorActionPreference = "Stop"
$mmdc = if ($env:MMDC) { $env:MMDC } else { "mmdc" }
if (-not (Test-Path $mmdc)) { Write-Error "mmdc 未安装：$mmdc"; exit 2 }
# mmdc.cmd 里调 node；DSH 的 node 不在 PATH 上，补进去
# 若 node 不在 PATH，用 $env:NODE_BIN 指过去
if ($env:NODE_BIN) { $env:PATH = $env:NODE_BIN + ";" + $env:PATH }
if (-not (Test-Path $Path)) { Write-Error "找不到输入：$Path"; exit 2 }
$lines = Get-Content -LiteralPath $Path -Encoding UTF8
$blocks = @(); $cur = $null
foreach ($l in $lines) {
  if ($l.Trim() -eq '```mermaid') { $cur = New-Object System.Collections.ArrayList; continue }
  if ($null -ne $cur) {
    if ($l.Trim() -eq '```') { $blocks += ,$cur; $cur = $null; continue }
    [void]$cur.Add($l)
  }
}
if ($blocks.Count -eq 0) { Write-Error "这份 md 里没有 mermaid 块"; exit 3 }
if ($Check) {
  $bad = 0
  for ($i = 1; $i -le $blocks.Count; $i++) {
    $o = Join-Path $env:TEMP ("mmdchk-" + [guid]::NewGuid().ToString("N") + ".png")
    $mm = Join-Path $env:TEMP ("mmdchk-" + [guid]::NewGuid().ToString("N") + ".mmd")
    Set-Content -LiteralPath $mm -Value ($blocks[$i-1] -join "`n") -Encoding UTF8
    & $mmdc -i $mm -o $o -b "#1e1e1e" -t dark --size $Width -s 2 -p $env:PUPPETEER_CONFIG 2>&1 | Out-Null
    if (Test-Path $o) { Write-Output ("块 {0}: OK" -f $i); Remove-Item $o -Force } else { Write-Output ("块 {0}: 渲染失败" -f $i); $bad++ }
    Remove-Item $mm -Force -ErrorAction SilentlyContinue
  }
  if ($bad -gt 0) { exit 5 } else { exit 0 }
}
if ($Block -lt 1 -or $Block -gt $blocks.Count) { Write-Error "Block 越界：共 $($blocks.Count) 块"; exit 3 }
$tmp = Join-Path $env:TEMP ("mmd-" + [guid]::NewGuid().ToString("N") + ".mmd")
Set-Content -LiteralPath $tmp -Value ($blocks[$Block-1] -join "`n") -Encoding UTF8
if ([string]::IsNullOrWhiteSpace($Out)) {
  $dir = if ($env:OUT_DIR) { $env:OUT_DIR } else { $env:TEMP }
  if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
  $base = [IO.Path]::GetFileNameWithoutExtension($Path)
  $Out = Join-Path $dir ("{0}-block{1}.png" -f $base, $Block)
}
& $mmdc -i $tmp -o $Out -b "#1e1e1e" -t dark --size $Width -s 2 -p $env:PUPPETEER_CONFIG 2>&1 | Out-Null
Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
if (Test-Path $Out) { Write-Output "OK $Out"; (Get-Item $Out).Length } else { Write-Error "渲染失败"; exit 4 }
