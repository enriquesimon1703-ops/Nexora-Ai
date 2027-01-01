[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$downloadUrl = "https://www.comfy.org/download"

Write-Host ""
Write-Host "NEXORA AI - Asistente de preparacion multimedia" -ForegroundColor Cyan
Write-Host "Diagnostico local de solo lectura. No instala ni descarga software." -ForegroundColor Yellow
Write-Host ""

try {
    $os = Get-CimInstance -ClassName Win32_OperatingSystem
    $computer = Get-CimInstance -ClassName Win32_ComputerSystem
    $gpus = @(Get-CimInstance -ClassName Win32_VideoController -ErrorAction SilentlyContinue)
    $systemDrive = $env:SystemDrive
    $disk = Get-CimInstance -ClassName Win32_LogicalDisk -Filter "DeviceID='$systemDrive'"
} catch {
    Write-Warning ("No se pudo completar todo el diagnostico: " + $_.Exception.Message)
}

if ($os) {
    Write-Host ("Sistema: {0} ({1})" -f $os.Caption, $os.Version)
    $windowsBuild = [version]$os.Version
    if ($windowsBuild -ge [version]"10.0.22000") {
        Write-Host "Windows 11: detectado" -ForegroundColor Green
    } else {
        Write-Warning "No se detecto Windows 11. Comprueba los requisitos actuales de AMD ROCm antes de continuar."
    }
}
if ($computer -and $computer.TotalPhysicalMemory) {
    Write-Host ("RAM instalada: {0:N1} GB" -f ($computer.TotalPhysicalMemory / 1GB))
}
if ($disk) {
    Write-Host ("Espacio libre en {0}: {1:N1} GB" -f $systemDrive, ($disk.FreeSpace / 1GB))
    Write-Host "Los modelos de imagen y video pueden necesitar mucho espacio adicional."
}
if ($gpus.Count -gt 0) {
    Write-Host ""
    Write-Host "Adaptadores graficos detectados:"
    foreach ($gpu in $gpus) { Write-Host (" - " + $gpu.Name) }
    $gpuNames = ($gpus | ForEach-Object { $_.Name }) -join " "
    if ($gpuNames -match "7900\s*(XT|XTX)") {
        Write-Host "Recomendacion: ComfyUI Desktop para AMD Radeon RX 7900; arquitectura AMD gfx1100." -ForegroundColor Green
        Write-Host "No selecciones el paquete CUDA/NVIDIA."
    } elseif ($gpuNames -match "AMD|Radeon") {
        Write-Host "Recomendacion: edicion AMD/ROCm de ComfyUI Desktop. Verifica la compatibilidad exacta de tu GPU."
    } elseif ($gpuNames -match "NVIDIA|GeForce") {
        Write-Host "Recomendacion: edicion NVIDIA/CUDA de ComfyUI Desktop."
    } elseif ($gpuNames -match "Intel|Arc") {
        Write-Host "Recomendacion: edicion Intel de ComfyUI Desktop, si esta disponible para tu modelo."
    } else {
        Write-Warning "No se pudo identificar el proveedor de GPU. Consulta la matriz oficial antes de instalar."
    }
} else {
    Write-Warning "No se detecto un adaptador grafico. Puede faltar el controlador o la informacion WMI."
}

$comfyRunning = $false
$client = $null
try {
    $client = New-Object System.Net.Sockets.TcpClient
    $async = $client.BeginConnect("127.0.0.1", 8188, $null, $null)
    if ($async.AsyncWaitHandle.WaitOne(800, $false)) {
        $client.EndConnect($async)
        $comfyRunning = $true
    }
} catch {
    $comfyRunning = $false
} finally {
    if ($client) { $client.Dispose() }
}
if ($comfyRunning) {
    Write-Host "ComfyUI responde en 127.0.0.1:8188." -ForegroundColor Green
} else {
    Write-Host "ComfyUI no esta escuchando en 127.0.0.1:8188." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Siguiente paso: abre la pagina oficial de ComfyUI Desktop y selecciona el paquete compatible con tu GPU."
Write-Host "Pagina oficial: $downloadUrl"
$answer = Read-Host "¿Quieres abrir ahora la pagina oficial? (S/N)"
if ($answer -match "^(S|SI|Y|YES)$") {
    Start-Process -FilePath $downloadUrl
    Write-Host "Pagina oficial abierta. Revisa el editor, el publicador y los requisitos antes de instalar." -ForegroundColor Green
} else {
    Write-Host "No se abrio ninguna pagina y no se modifico el equipo."
}
Write-Host ""
Write-Host "Cuando ComfyUI este instalado e iniciado, vuelve a NEXORA y comprueba el motor local."
