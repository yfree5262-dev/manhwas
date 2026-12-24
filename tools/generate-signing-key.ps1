param(
    [string]$Alias = "extension-key",
    [string]$Keystore = "release.jks",
    [string]$Output = "release.jks.b64",
    [int]$Validity = 10000
)

$ErrorActionPreference = "Stop"
$keytool = (Get-Command keytool -ErrorAction Stop).Source

if (Test-Path $Keystore) {
    throw "Ya existe '$Keystore'. No lo sobrescribas: reutilízalo o elige otro nombre."
}

& $keytool -genkeypair -v -keystore $Keystore -alias $Alias `
    -keyalg RSA -keysize 2048 -validity $Validity

# ASCII sin BOM ni salto de línea: Out-File en Windows PowerShell 5.1 guarda UTF-16LE
# y produciría un SIGNING_KEY inválido al pegarlo en GitHub Secrets.
[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path $Keystore))) |
    Set-Content -NoNewline -Encoding ascii $Output

Write-Host "Listo: '$Output' contiene el keystore en Base64 (sin BOM ni nueva línea)."
Write-Host "Pega su contenido en el secreto SIGNING_KEY y guarda '$Keystore' fuera del repositorio."
