"""截取副屏并识别商品价格及运费。

将显示价格和运费的网页放在副屏可见区域，直接运行脚本即可截图并识别。
也可以传入已有截图的路径。截图和 OCR 均在 Windows 本地完成。
"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unicodedata


POWERSHELL_SETUP = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
"""

CAPTURE_SCRIPT = r"""
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class ScreenCaptureDpi {
    [DllImport("user32.dll", SetLastError = true)]
    public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
}
'@
# 使用每显示器 DPI 感知模式，使屏幕边界和截图使用相同的实际像素坐标。
$previousDpi = [ScreenCaptureDpi]::SetThreadDpiAwarenessContext([IntPtr](-4))
if ($previousDpi -eq [IntPtr]::Zero) { throw '无法启用每显示器 DPI 感知。' }
try {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $screen = [System.Windows.Forms.Screen]::AllScreens |
        Where-Object { -not $_.Primary } | Select-Object -First 1
    if ($null -eq $screen) { throw '未检测到副屏，请将 Windows 显示模式设为「扩展」。' }

    $bounds = $screen.Bounds
    $bitmap = [System.Drawing.Bitmap]::new($bounds.Width, $bounds.Height)
    try {
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        try {
            $graphics.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
        } finally { $graphics.Dispose() }
        $bitmap.Save($env:SHIPPING_OCR_IMAGE, [System.Drawing.Imaging.ImageFormat]::Png)
    } finally { $bitmap.Dispose() }
} finally {
    $null = [ScreenCaptureDpi]::SetThreadDpiAwarenessContext($previousDpi)
}
"""

OCR_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object {
        $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and
        $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    } | Select-Object -First 1
function Wait-WinRT($operation, [Type]$resultType) {
    $task = $asTask.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}
$language = [Windows.Globalization.Language]::new('zh-Hans-CN')
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if ($null -eq $engine) { throw 'Missing Windows Chinese (Simplified) OCR language support.' }
$file = Wait-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:SHIPPING_OCR_IMAGE)) ([Windows.Storage.StorageFile])
$stream = Wait-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
try {
    $decoder = Wait-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Wait-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    try {
        $result = Wait-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        ConvertTo-Json -InputObject @($result.Lines | ForEach-Object Text) -Compress
    } finally { $bitmap.Dispose() }
} finally { $stream.Dispose() }
"""

CURRENCIES = {"¥": "CNY", "RMB": "CNY", "CNY": "CNY", "RM": "MYR", "MYR": "MYR"}
CURRENCY_PATTERN = r"MYR|CNY|RMB|RM|¥"
AMOUNT_PATTERN = r"\d+(?:[.·]\d{1,2})?"
SHIPPING = re.compile(
    r"(?P<free>\A(?:(?:全国)?包邮|免运费|(?:运费|快递费|配送费):?(?:包邮|免费))[。!]?\Z)|"
    r"(?:运费|快递费|配送费)[:：]?"
    rf"(?P<currency>{CURRENCY_PATTERN})?"
    rf"(?P<amount>{AMOUNT_PATTERN})(?![\d.·]|,\d|(?:元)?[-~～至到]\d)"
    r"(?P<yuan>元)?(?P<minimum>起)?(?![-~～至到]\d)",
    re.IGNORECASE,
)
PRICE_VALUE = (
    rf"(?P<currency>{CURRENCY_PATTERN})(?P<amount>{AMOUNT_PATTERN})(?![\d.·]|,\d)"
    rf"(?:[-~—至到](?P<upper_currency>{CURRENCY_PATTERN})?"
    rf"(?P<upper_amount>{AMOUNT_PATTERN})(?![\d.·]|,\d))?(?P<minimum>起)?"
)
LABELED_PRICE = re.compile(rf"(?P<label>新人价|首件预估到手价|常规价|商品价|批发价):?{PRICE_VALUE}", re.I)
UNLABELED_PRICE = re.compile(PRICE_VALUE, re.I)


def run_powershell(script: str, image: Path) -> str:
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", POWERSHELL_SETUP + script],
        env={**os.environ, "SHIPPING_OCR_IMAGE": str(image)},
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Windows PowerShell 执行失败。")
    return result.stdout


def read_lines(image: Path) -> list[str]:
    return json.loads(run_powershell(OCR_SCRIPT, image))


def normalize_line(line: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", line))


def find_shipping(lines: list[str]) -> list[dict]:
    results = []
    for line in lines:
        normalized = normalize_line(line)
        for match in SHIPPING.finditer(normalized):
            if match["free"]:
                item = {"类型": "包邮", "金额": "0", "币种": None, "识别原文": line}
            else:
                currency = CURRENCIES.get((match["currency"] or "").upper())
                if currency is None and match["yuan"]:
                    currency = "CNY"
                item = {
                    "类型": "起步价" if match["minimum"] else "金额",
                    "金额": match["amount"].replace("·", "."),
                    "币种": currency,
                    "识别原文": line,
                }
            if item not in results:
                results.append(item)
    return results


def find_prices(lines: list[str]) -> list[dict]:
    results = []
    previous = ""
    for line in lines:
        normalized = normalize_line(line)
        matches = [(match["label"], match) for match in LABELED_PRICE.finditer(normalized)]
        # 同一行可能同时出现带标签的新人价和无标签的常规价。
        remainder = LABELED_PRICE.sub("", normalized)
        regular = UNLABELED_PRICE.fullmatch(remainder)
        if regular and not previous.rstrip(":").endswith(("运费", "快递费", "配送费")):
            matches.append(("常规价", regular))
        for label, match in matches:
            currency = CURRENCIES[match["currency"].upper()]
            if match["upper_currency"] and CURRENCIES[match["upper_currency"].upper()] != currency:
                continue
            amount = match["amount"].replace("·", ".")
            item = {"类型": label, "币种": currency, "识别原文": line}
            if match["upper_amount"]:
                item.update(最低金额=amount, 最高金额=match["upper_amount"].replace("·", "."))
            else:
                item["金额"] = amount
                if match["minimum"]:
                    item["起步价"] = True
            if item not in results:
                results.append(item)
        previous = normalized
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image", nargs="?", type=Path, help="已有截图（PNG 或 JPG）。省略时自动截取副屏。")
    args = parser.parse_args()
    image = args.image.resolve() if args.image is not None else None
    if image is not None and not image.is_file():
        parser.error(f"找不到截图文件：{image}")

    stage = "OCR"
    try:
        if image is None:
            stage = "副屏截图"
            with TemporaryDirectory(prefix="shipping_ocr_") as directory:
                screenshot = Path(directory) / "secondary.png"
                run_powershell(CAPTURE_SCRIPT, screenshot)
                stage = "OCR"
                lines = read_lines(screenshot)
        else:
            lines = read_lines(image)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(2, f"{stage}失败：{error}\n")
    matches = find_shipping(lines)
    output = {"运费": matches, "商品价格": find_prices(lines)}
    if not matches:
        output["提示"] = "未识别到明确的运费。请检查截图中运费是否清晰可见。"
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0 if matches else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    raise SystemExit(main())
