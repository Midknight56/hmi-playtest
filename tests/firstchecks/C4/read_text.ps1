param([Parameter(Mandatory = $true)][string] $ImagePath)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$fileType = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$streamType = [Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType = WindowsRuntime]
$decoderType = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$bitmapType = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$resultType = [Windows.Media.Ocr.OcrResult, Windows.Media.Ocr, ContentType = WindowsRuntime]
$engineType = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType = WindowsRuntime]
$languageType = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and
    $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}

function Get-AsyncResult($Operation, [type] $ResultType) {
    $task = $asTask.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    $task.GetAwaiter().GetResult()
}

$engine = $engineType::TryCreateFromLanguage($languageType::new('en-US'))
if (-not $engine) { throw 'English text recognition is unavailable.' }

$path = (Resolve-Path -LiteralPath $ImagePath).ProviderPath
$file = Get-AsyncResult ($fileType::GetFileFromPathAsync($path)) $fileType
$stream = Get-AsyncResult ($file.OpenReadAsync()) $streamType
try {
    $decoder = Get-AsyncResult ($decoderType::CreateAsync($stream)) $decoderType
    $bitmap = Get-AsyncResult ($decoder.GetSoftwareBitmapAsync()) $bitmapType
    try {
        $result = Get-AsyncResult ($engine.RecognizeAsync($bitmap)) $resultType
        $words = @(foreach ($line in $result.Lines) {
            foreach ($word in $line.Words) {
                $rect = $word.BoundingRect
                @{
                    text = $word.Text
                    box = @($rect.Left, $rect.Top, $rect.Right, $rect.Bottom)
                }
            }
        })
        ConvertTo-Json -InputObject $words -Depth 3 -Compress
    }
    finally {
        $bitmap.Dispose()
    }
}
finally {
    $stream.Dispose()
}
