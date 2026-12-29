# Construye el instalador en Windows. Uso (PowerShell, desde archivo-cronologico):
#   powershell -ExecutionPolicy Bypass -File packaging\construir.ps1
# Requisitos: Python 3.13, Tesseract en C:\Program Files\Tesseract-OCR, Inno Setup 6.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$version = (Select-String -Path src\hj_archivo\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
Write-Host "Versión $version"

python packaging\hacer_icono.py
python -m PyInstaller --noconfirm --clean packaging\ArchivoCronologico.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller ha fallado" }

# Tesseract: programa y bibliotecas del sistema + idiomas fijados (los mismos de las pruebas).
$tsrc = "C:\Program Files\Tesseract-OCR"
$tdst = "dist\ArchivoCronologico\tesseract"
New-Item -ItemType Directory -Force -Path "$tdst\tessdata" | Out-Null
Copy-Item "$tsrc\tesseract.exe" $tdst
Copy-Item "$tsrc\*.dll" $tdst
$langs = @{
  "spa" = "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464";
  "eng" = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2";
  "osd" = "9cf5d576fcc47564f11265841e5ca839001e7e6f38ff7f7aacf46d15a96b00ff"
}
foreach ($l in $langs.Keys) {
  $f = "$tdst\tessdata\$l.traineddata"
  Invoke-WebRequest "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/$l.traineddata" -OutFile $f
  $h = (Get-FileHash $f -Algorithm SHA256).Hash.ToLower()
  if ($h -ne $langs[$l]) { throw "Huella incorrecta en $l.traineddata: $h" }
}
if (Test-Path "$tsrc\tessdata\configs") { Copy-Item -Recurse "$tsrc\tessdata\configs" "$tdst\tessdata\" }

# Autoprueba del programa ya empaquetado (sin tocar archivos del usuario).
$p = Start-Process -FilePath "dist\ArchivoCronologico\ArchivoCronologico.exe" -ArgumentList "--autoprueba","--sin-pantalla" -Wait -PassThru
$rep = "dist\ArchivoCronologico\autoprueba.txt"
if (Test-Path $rep) { Get-Content $rep; Remove-Item $rep } else { Get-Content "$env:TEMP\autoprueba.txt" }
if ($p.ExitCode -ne 0) { throw "La autoprueba del programa empaquetado ha fallado" }

$iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
& $iscc "/DAppVersion=$version" packaging\instalador.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup ha fallado" }
Get-ChildItem dist\*.exe | ForEach-Object { "{0}  {1:N1} MB" -f $_.Name, ($_.Length / 1MB) }
