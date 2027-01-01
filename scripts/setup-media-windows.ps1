[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$downloadUrl = "https://www.comfy.org/download"
$apiBase = "http://127.0.0.1:8188"

function Get-ComfyJson {
    param([Parameter(Mandatory=$true)][string]$Path)
    try {
        return Invoke-RestMethod -Uri ($apiBase + $Path) -Method Get -TimeoutSec 4 -UseBasicParsing
    } catch {
        return $null
    }
}

Write-Host ""
Write-Host "NEXORA AI - Diagnostico multimedia para Windows" -ForegroundColor Cyan
Write-Host "Solo lectura: no instala, descarga, elimina ni modifica archivos." -ForegroundColor Yellow
Write-Host ""

$os = $null
$computer = $null
$gpus = @()
$disk = $null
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
    if ([version]$os.Version -ge [version]"10.0.22000") {
        Write-Host "Windows 11: detectado" -ForegroundColor Green
    } else {
        Write-Warning "No se detecto Windows 11. Verifica los requisitos AMD/ROCm vigentes."
    }
}
if ($computer -and $computer.TotalPhysicalMemory) {
    Write-Host ("RAM instalada: {0:N1} GB" -f ($computer.TotalPhysicalMemory / 1GB))
}
if ($disk) {
    Write-Host ("Espacio libre en {0}: {1:N1} GB" -f $systemDrive, ($disk.FreeSpace / 1GB))
    Write-Host "El espacio necesario depende de los modelos de imagen y video que elijas."
}

$gpuNames = ($gpus | ForEach-Object { $_.Name }) -join " "
if ($gpus.Count -gt 0) {
    Write-Host ""
    Write-Host "Adaptadores graficos:"
    foreach ($gpu in $gpus) { Write-Host (" - " + $gpu.Name) }
    if ($gpuNames -match "7900\s*(XT|XTX)") {
        Write-Host "GPU compatible con la ruta AMD ROCm: RX 7900 XT/XTX (gfx1100)." -ForegroundColor Green
        Write-Host "Selecciona AMD/ROCm; no selecciones CUDA/NVIDIA."
    } elseif ($gpuNames -match "AMD|Radeon") {
        Write-Host "GPU AMD detectada. Confirma el modelo exacto en la matriz oficial de compatibilidad."
    } elseif ($gpuNames -match "NVIDIA|GeForce") {
        Write-Host "GPU NVIDIA detectada. La ruta de instalacion sera distinta."
    } elseif ($gpuNames -match "Intel|Arc") {
        Write-Host "GPU Intel detectada. Confirma que el paquete Intel sea compatible con tu modelo."
    } else {
        Write-Warning "No se pudo identificar la ruta de aceleracion para esta GPU."
    }
} else {
    Write-Warning "No se detecto un adaptador grafico mediante WMI."
}

Write-Host ""
Write-Host "Comprobando la API local de ComfyUI..."
$systemStats = Get-ComfyJson -Path "/system_stats"
if ($null -ne $systemStats) {
    Write-Host "API de ComfyUI: disponible en 127.0.0.1:8188." -ForegroundColor Green
    if ($systemStats.system) {
        Write-Host ("ComfyUI Python: {0}" -f $systemStats.system.python_version)
        Write-Host ("ComfyUI version: {0}" -f $systemStats.system.comfyui_version)
    }
    $deviceList = @($systemStats.devices)
    if ($deviceList.Count -gt 0) {
        Write-Host "Dispositivos que ComfyUI reporta:"
        foreach ($device in $deviceList) {
            $name = if ($device.name) { $device.name } else { "Dispositivo sin nombre" }
            Write-Host (" - {0}" -f $name)
            if ($device.vram_total) {
                Write-Host ("   VRAM total: {0:N1} GB" -f ($device.vram_total / 1GB))
            }
        }
    } else {
        Write-Warning "ComfyUI respondio, pero no reporto dispositivos aceleradores."
    }

    $modelEndpoints = @(
        @{ Label = "Checkpoints"; Path = "/models/checkpoints" },
        @{ Label = "LoRA"; Path = "/models/loras" },
        @{ Label = "VAE"; Path = "/models/vae" },
        @{ Label = "Modelos de difusion"; Path = "/models/diffusion_models" }
    )
    Write-Host ""
    Write-Host "Inventario local de modelos:"
    foreach ($entry in $modelEndpoints) {
        $items = Get-ComfyJson -Path $entry.Path
        if ($null -eq $items) {
            Write-Host (" - {0}: catalogo no disponible" -f $entry.Label) -ForegroundColor Yellow
        } else {
            $count = @($items).Count
            Write-Host (" - {0}: {1} elemento(s)" -f $entry.Label, $count)
            if ($count -gt 0) {
                $sample = @($items | Select-Object -First 3) -join ", "
                Write-Host ("   Ejemplos: {0}" -f $sample)
            }
        }
    }
} else {
    Write-Host "ComfyUI no responde en 127.0.0.1:8188." -ForegroundColor Yellow
    Write-Host "Si ya esta instalado, abre ComfyUI Desktop y espera a que el build indique Running."
}

Write-Host ""
Write-Host "Pagina oficial: $downloadUrl"
Write-Host "Consulta la compatibilidad de GPU, los requisitos y las licencias de cada modelo."
$answer = Read-Host "¿Quieres abrir la pagina oficial de ComfyUI? (S/N)"
if ($answer -match "^(S|SI|Y|YES)$") {
    Start-Process -FilePath $downloadUrl
    Write-Host "Pagina oficial abierta. Revisa y confirma cualquier instalacion directamente en ComfyUI." -ForegroundColor Green
} else {
    Write-Host "No se abrio ninguna pagina."
}
Write-Host ""
Write-Host "Diagnostico terminado. No se realizo ninguna instalacion ni se modifico el equipo."
