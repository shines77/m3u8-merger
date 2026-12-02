param(
    [Parameter(Mandatory)] [string] $FfmpegBin,
    [Parameter(Mandatory)] [string] $FfmpegLicense,
    [Parameter(Mandatory)] [string] $FfmpegSource,
    [Parameter(Mandatory)] [string] $Iscc,
    [string] $Application = (Join-Path $PSScriptRoot 'build/Release/M3U8Merger.exe'),
    [string] $Version = '1.0.0'
)

$ErrorActionPreference = 'Stop'

function Assert-Win32Executable([string] $Path) {
    $stream = [IO.File]::OpenRead($Path)
    try {
        $reader = [IO.BinaryReader]::new($stream)
        if ($reader.ReadUInt16() -ne 0x5A4D) { throw "Not a PE executable: $Path" }
        $stream.Position = 0x3C
        $stream.Position = $reader.ReadUInt32()
        if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne 0x14C) {
            throw "The release requires a Win32 (x86) executable: $Path"
        }
    } finally {
        $stream.Dispose()
    }
}

$appExe = (Resolve-Path -LiteralPath $Application).Path
$bin = (Resolve-Path -LiteralPath $FfmpegBin).Path
$license = (Resolve-Path -LiteralPath $FfmpegLicense).Path
$compiler = (Resolve-Path -LiteralPath $Iscc).Path
foreach ($file in @($appExe, (Join-Path $bin 'ffmpeg.exe'), (Join-Path $bin 'ffprobe.exe'))) {
    Assert-Win32Executable $file
}
$dist = Join-Path $PSScriptRoot 'dist'
$work = Join-Path $PSScriptRoot ('.build/release-' + [Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($dist) | Out-Null
[IO.Directory]::CreateDirectory($work) | Out-Null
$notice = Join-Path $work 'ffmpeg-source.txt'
$stagedExe = Join-Path $work 'M3U8Merger.exe'
Copy-Item -LiteralPath $appExe -Destination $stagedExe
[IO.File]::WriteAllLines($notice, @(
    'FFmpeg and FFprobe are separate command-line programs.',
    'Corresponding source and build information:',
    $FfmpegSource
))

$installer = Join-Path $PSScriptRoot 'setup.iss'
$buildArgs = @(
    "/DAppVersion=$Version", "/DAppExe=$stagedExe", "/DFFmpegBin=$bin", "/DFFmpegLicense=$license",
    "/DFFmpegNotice=$notice", "/DDistribution=$dist", $installer
)
& $compiler @buildArgs
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed with exit code $LASTEXITCODE" }

$portable = Join-Path $dist 'M3U8Merger-Portable.exe'
Copy-Item -LiteralPath $stagedExe -Destination $portable -Force
Get-FileHash -LiteralPath $stagedExe, $portable, (Join-Path $dist 'M3U8Merger-Setup-Win32.exe')
