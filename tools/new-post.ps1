[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$Title,
  [Parameter(Mandatory = $true)][string]$Category,
  [Parameter(Mandatory = $true)][string[]]$Tags,
  [Parameter(Mandatory = $true)][string]$ImageFile,
  [string]$Slug,
  [string]$Description,
  [string]$Date,
  [string]$RepositoryRoot = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $RepositoryRoot).Path
$postsRoot = Join-Path $root '_posts'
if (-not (Test-Path -LiteralPath $postsRoot -PathType Container)) {
  throw "文章目录不存在: $postsRoot"
}

$Title = $Title.Trim()
$Category = $Category.Trim()
if (-not $Title) { throw '标题不能为空。' }
if ($Title -match '[\[\]]') { throw '标题暂不支持方括号，以免破坏图片替代文字。' }

$validCategories = @(Get-ChildItem -LiteralPath $postsRoot -Directory | Select-Object -ExpandProperty Name)
if ($Category -notin $validCategories) {
  throw "分类必须是已有目录之一: $($validCategories -join '、')"
}

$cleanTags = @($Tags | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if (-not $cleanTags) { throw '至少提供一个非空标签。' }
$normalizedTags = @{}
foreach ($tag in $cleanTags) {
  $key = $tag.Normalize([Text.NormalizationForm]::FormKC).ToLowerInvariant() -replace '\s', ''
  if ($normalizedTags.ContainsKey($key)) { throw "存在重复标签: $tag" }
  $normalizedTags[$key] = $true
}

if ($ImageFile -ne (Split-Path -Leaf $ImageFile) -or $ImageFile -in @('.', '..')) {
  throw 'ImageFile 只填写图片文件名，不要包含目录。'
}
if ($ImageFile -match '\s|[\[\]\(\)#%]') {
  throw 'ImageFile 不能包含空白、方括号、圆括号、# 或 %。'
}

if (-not $Slug) { $Slug = $Title }
$Slug = $Slug.Trim().Normalize([Text.NormalizationForm]::FormKC)
$Slug = [regex]::Replace($Slug, '[\s<>:"/\\|?*#%]+', '-')
$Slug = $Slug.Trim([char[]]@('-', '.'))
if (-not $Slug) { throw 'Slug 不能为空。' }
if ($Slug -match '[\[\]\(\)]') { throw 'Slug 不能包含方括号或圆括号。' }

$slugOwners = Get-ChildItem -LiteralPath $postsRoot -Recurse -Filter '*.md' -File |
  ForEach-Object {
    if ($_.Name -match '^\d{4}-\d{2}-\d{2}-(.+)\.md$') {
      [PSCustomObject]@{ Slug = $Matches[1]; Path = $_.FullName }
    }
  }
$slugKey = $Slug.Normalize([Text.NormalizationForm]::FormKC).ToLowerInvariant()
$duplicate = $slugOwners | Where-Object {
  $_.Slug.Normalize([Text.NormalizationForm]::FormKC).ToLowerInvariant() -eq $slugKey
} | Select-Object -First 1
if ($duplicate) { throw "永久链接已存在: $($duplicate.Path)" }

if ($Date) {
  $published = [DateTimeOffset]::Parse($Date)
} else {
  $published = [DateTimeOffset]::Now
}
$published = $published.ToOffset([TimeSpan]::FromHours(8))
$now = [DateTimeOffset]::Now.ToOffset([TimeSpan]::FromHours(8))
if ($published -gt $now.AddMinutes(5)) {
  throw '发布日期晚于当前时间超过 5 分钟；请检查是否误用了未来时间。'
}

$targetDirectory = Join-Path $postsRoot $Category
$targetName = '{0}-{1}.md' -f $published.ToString('yyyy-MM-dd'), $Slug
$targetPath = Join-Path $targetDirectory $targetName
if (Test-Path -LiteralPath $targetPath) { throw "目标文件已存在: $targetPath" }

function ConvertTo-YamlString([string]$Value) {
  return $Value | ConvertTo-Json -Compress
}

$lines = [System.Collections.Generic.List[string]]::new()
$lines.Add('---')
$lines.Add("title: $(ConvertTo-YamlString $Title)")
$lines.Add("date: $($published.ToString('yyyy-MM-dd HH:mm:ss')) +0800")
$lines.Add("categories: [$(ConvertTo-YamlString $Category)]")
$tagYaml = ($cleanTags | ForEach-Object { ConvertTo-YamlString $_ }) -join ','
$lines.Add("tags: [$tagYaml]")
$lines.Add('comments: true')
$lines.Add("img_path: /img/$Category")
if ($Description) { $lines.Add("description: $(ConvertTo-YamlString $Description)") }
$lines.Add('---')
$lines.Add('')
$lines.Add("![$Title]($ImageFile)")
$lines.Add('')
$lines.Add('<!-- 在这里开始正文。 -->')
$lines.Add('')

[IO.File]::WriteAllLines($targetPath, $lines, [Text.UTF8Encoding]::new($false))
"已创建: $targetPath"
"原图请放到 myCDN 仓库: img\$Category\$ImageFile"
"发布前检查: python tests/content_checks.py --source-dir . --cdn-root ..\myCDN"
