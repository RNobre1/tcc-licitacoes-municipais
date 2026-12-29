@echo off
setlocal
title Pesquisa de precos
set "SELF=%~f0"
powershell -NoProfile -Command "$t = [IO.File]::ReadAllText($env:SELF, [Text.Encoding]::UTF8); $m = '#--- Power' + 'Shell ---'; Invoke-Expression $t.Substring($t.IndexOf($m))"
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
#--- PowerShell ---
# Double-click on the notebook: installs Tailscale, joins the private network with the approval of
# the owner's phone, finds the Mac, and leaves a shortcut to the system on the desktop. It can run
# again at any time: what is already done is skipped.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Say($text) { Write-Host ''; Write-Host $text -ForegroundColor Cyan }
function Stop-Setup($text) { Write-Host ''; Write-Host "PAREI: $text" -ForegroundColor Yellow; exit 1 }
trap { Stop-Setup "aconteceu algo que este arquivo não esperava. Tire uma foto desta janela e abra o arquivo de novo. Detalhe: $_" }

$exe = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
function Get-Network {
    # Windows PowerShell turns what a program writes to its error output into an exception.
    $ErrorActionPreference = 'Continue'
    $json = (& $exe status --json 2>$null) -join "`n"
    if ($json) { $json | ConvertFrom-Json }
}

if ([Environment]::OSVersion.Version.Major -lt 10) { Stop-Setup 'este Windows é antigo. Precisa ser o 10 ou o 11.' }

Say '1 de 5: programa da rede privada (Tailscale)'
if (Test-Path $exe) {
    Write-Host 'Já está instalado.'
} else {
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'AMD64') { 'amd64' } else { 'x86' }
    $msi = Join-Path $env:TEMP 'tailscale-setup.msi'
    Write-Host 'Baixando do site oficial, cerca de 170 MB...'
    curl.exe --fail --location --progress-bar --output $msi "https://pkgs.tailscale.com/stable/tailscale-setup-latest-$arch.msi"
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'não consegui baixar. Confira a internet e abra este arquivo de novo.' }
    $signature = Get-AuthenticodeSignature $msi
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notlike '*Tailscale Inc.*') {
        Remove-Item $msi
        Stop-Setup 'o arquivo baixado não tem a assinatura da Tailscale. Nada foi instalado.'
    }
    Write-Host 'Instalando. O Windows vai pedir permissão: clique em Sim e espere um minuto.'
    try {
        Start-Process msiexec.exe -Verb RunAs -Wait -ArgumentList "/i `"$msi`" /qn /norestart TS_NOLAUNCH=1"
    } catch {
        Stop-Setup 'sem a permissão do Windows não dá para instalar. Abra este arquivo de novo e clique em Sim.'
    }
    Remove-Item $msi -ErrorAction SilentlyContinue
    if (-not (Test-Path $exe)) { Stop-Setup 'a instalação não terminou. Reinicie o notebook e abra este arquivo de novo.' }
}

Say '2 de 5: entrar na rede privada'
$network = $null
foreach ($try in 1..30) {
    $network = Get-Network
    if ($network -and $network.BackendState -notin 'NoState', 'Starting') { break }
    Start-Sleep -Seconds 1
}
if (-not $network) { Stop-Setup 'a Tailscale não respondeu. Reinicie o notebook e abra este arquivo de novo.' }
if ($network.BackendState -ne 'Running') {
    Write-Host 'Vai aparecer um QR code. Leia com o SEU celular, entre na SUA conta e aprove este notebook.'
    Write-Host 'Se o QR code sair torto, digite o endereço que aparece junto dele no navegador do Mac.'
    $wait = if ($env:SETUP_LOGIN_WAIT) { $env:SETUP_LOGIN_WAIT } else { '10m' }
    & $exe up --unattended --qr --timeout=$wait
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'o notebook ainda não entrou na rede. Abra este arquivo de novo: ele continua daqui.' }
    $network = Get-Network
}
Write-Host 'Conectado. A ligação volta sozinha quando o notebook reiniciar.'

Say '3 de 5: encontrar o Mac'
$macs = @($network.Peer.PSObject.Properties | ForEach-Object { $_.Value } | Where-Object { $_.OS -eq 'macOS' })
if ($macs.Count -gt 1) { $macs = @($macs | Where-Object { $_.Online }) }
if ($macs.Count -eq 0) { Stop-Setup 'nenhum Mac ligado na rede privada. Ligue o sistema no Mac, confira se o QR code foi aprovado na mesma conta e abra este arquivo de novo.' }
if ($macs.Count -gt 1) { Stop-Setup "há mais de um Mac ligado na rede privada: $(($macs | ForEach-Object { $_.HostName }) -join ', '). Desligue a Tailscale no que não tem o sistema e abra este arquivo de novo." }
$address = 'https://' + $macs[0].DNSName.TrimEnd('.')
Write-Host $address

Say '4 de 5: atalho e energia'
$browser = foreach ($name in 'chrome.exe', 'msedge.exe') {
    foreach ($root in 'HKCU:', 'HKLM:') {
        $path = (Get-ItemProperty "$root\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\$name" -ErrorAction SilentlyContinue).'(default)'
        if ($path) { $path.Trim('"') }
    }
}
$browser = $browser | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browser) { Stop-Setup 'não achei o Chrome nem o Edge neste notebook.' }
# A browser of its own, with no history, no extension and no account of hers.
$data = Join-Path $env:LOCALAPPDATA 'PesquisaDePrecos'
$link = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Pesquisa de preços.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$shortcut.TargetPath = $browser
$shortcut.Arguments = "--user-data-dir=`"$data`" --no-first-run --no-default-browser-check $address/"
$shortcut.Save()
Write-Host 'Atalho "Pesquisa de preços" criado na área de trabalho.'
$awake = 'powercfg /change standby-timeout-ac 0 && powercfg /change hibernate-timeout-ac 0'
cmd.exe /c "($awake) >nul 2>&1"
$changed = $LASTEXITCODE -eq 0
if (-not $changed) {
    Write-Host 'O Windows vai pedir permissão para o notebook não dormir na tomada: clique em Sim.'
    try { $changed = (Start-Process cmd.exe -Verb RunAs -Wait -PassThru -WindowStyle Hidden -ArgumentList "/c $awake").ExitCode -eq 0 } catch { }
}
if ($changed) {
    Write-Host 'Na tomada, o notebook não dorme mais. Para voltar atrás: Configurações, Sistema, Energia.'
} else {
    Write-Host 'Falta uma coisa à mão: em Configurações, Sistema, Energia, escolha Nunca suspender na tomada.' -ForegroundColor Yellow
}

$dpi = (Get-ItemProperty 'HKCU:\Control Panel\Desktop\WindowMetrics' -ErrorAction SilentlyContinue).AppliedDPI
if (-not $dpi) { $dpi = 96 }
$pixels = (Get-CimInstance Win32_VideoController | Where-Object { $_.CurrentHorizontalResolution } | Select-Object -First 1).CurrentHorizontalResolution
# Below 1160 pixels, plus the scroll bar, the calculation leaves the side of the price list.
if ($dpi -gt 96 -and $pixels -and $pixels * 96 / $dpi -lt 1180) {
    $scale = [Math]::Max(100, 25 * [Math]::Floor($pixels * 4 / 1180))
    Write-Host "As letras do Windows estão grandes para a tela de preços. Em Configurações, Sistema, Tela, mude a Escala para $scale%." -ForegroundColor Yellow
}

Say '5 de 5: teste do sistema'
$page = $null
foreach ($try in 1..3) {
    try { $page = Invoke-WebRequest "$address/accounts/login/" -UseBasicParsing -TimeoutSec 30; break } catch { Start-Sleep -Seconds 3 }
}
if (-not $page -or $page.Content -notmatch 'Entrar') {
    Stop-Setup 'o notebook está pronto, mas o sistema não respondeu. Ligue o sistema no Mac e use o atalho da área de trabalho.'
}
Start-Process $link
Say 'Tudo certo. O sistema abriu numa janela própria. Falta só pausar as atualizações do Windows por 1 semana, na tela que abriu.'
try { Start-Process 'ms-settings:windowsupdate' } catch { }
exit 0
