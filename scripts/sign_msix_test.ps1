<#
.SYNOPSIS
    ローカルサイドローディング・WACK 検証用に MSIX パッケージへ自己署名証明書でテスト署名します。
.DESCRIPTION
    Windows 10/11 SDK の SignTool.exe を検出し、指定した Publisher と一致する自己署名コード署名証明書を
    CurrentUser\My ストアに作成（既存があれば再利用）して .msix ファイルに SHA256 署名します。
    ※ Partner Center 提出時は未署名の .msix をアップロードしてください（Microsoft が公式署名します）。
#>
param(
    [string]$MsixPath = "dist\syukatsu-support.msix",
    [string]$Publisher = "CN=4DC4D844-FA8F-4A72-AD0A-F6FBF35D3407",
    [string]$CertOutPath = "dist\syukatsu-support-test.cer"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $MsixPath)) {
    throw "MSIX file not found: $MsixPath"
}

$kitsRoot = "C:\Program Files (x86)\Windows Kits\10\bin"
$signTool = Get-ChildItem -Path $kitsRoot -Recurse -Filter "SignTool.exe" -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match "\\x64\\SignTool\.exe$" } |
    Sort-Object FullName |
    Select-Object -Last 1 -ExpandProperty FullName

if (-not $signTool) {
    throw "SignTool.exe not found under $kitsRoot. Install Windows 10/11 SDK first."
}

$cert = Get-ChildItem -Path "Cert:\CurrentUser\My" -CodeSigningCert |
    Where-Object { $_.Subject -eq $Publisher } |
    Select-Object -First 1

if (-not $cert) {
    Write-Host "[INFO] Creating self-signed code signing certificate for $Publisher ..."
    $cert = New-SelfSignedCertificate `
        -Type Custom `
        -Subject $Publisher `
        -KeyUsage DigitalSignature `
        -FriendlyName "SYUKATSU Support Test Signing" `
        -CertStoreLocation "Cert:\CurrentUser\My" `
        -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}")
}

$certDir = Split-Path -Parent $CertOutPath
if ($certDir -and -not (Test-Path $certDir)) {
    New-Item -ItemType Directory -Path $certDir | Out-Null
}
Export-Certificate -Cert $cert -FilePath $CertOutPath -Force | Out-Null
Write-Host "[INFO] Exported public test certificate: $CertOutPath"

& $signTool sign /fd SHA256 /sha1 $cert.Thumbprint $MsixPath
if ($LASTEXITCODE -ne 0) {
    throw "SignTool failed with exit code $LASTEXITCODE"
}

Write-Host "[SUCCESS] Test-signed MSIX: $MsixPath"
Write-Host "次の手順 (管理者 PowerShell で実行):"
Write-Host "  1) テスト証明書を一時信頼ストアへ追加: Import-Certificate -FilePath `"$CertOutPath`" -CertStoreLocation Cert:\LocalMachine\TrustedPeople"
Write-Host "  2) サイドロードインストール: Add-AppxPackage -Path `"$MsixPath`""
Write-Host "  3) 検証完了後にテスト証明書を削除: Remove-Item `"Cert:\CurrentUser\My\$($cert.Thumbprint)`""
