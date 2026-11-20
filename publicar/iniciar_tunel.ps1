# Abre un túnel público hacia la API de Ideator y le pasa la URL a Vercel (T90).
#
# Uso, desde la carpeta del proyecto y con Docker ya levantado (docker compose up -d):
#   powershell -ExecutionPolicy Bypass -File .\publicar\iniciar_tunel.ps1
#   powershell -ExecutionPolicy Bypass -File .\publicar\iniciar_tunel.ps1 -SinPush   (no hace commit ni push)
#
# Qué hace:
#   1. Revisa que cloudflared esté instalado y que la API responda en http://localhost:8000/health.
#   2. Abre un túnel rápido de Cloudflare (gratis, sin cuenta) y lee su URL https://xxxx.trycloudflare.com.
#   3. Escribe esa URL en frontend\vercel.json (el reenvío /api/* de Vercel).
#   4. Hace commit solo de ese archivo y push: Vercel vuelve a publicar solo en ~1 minuto.
#   5. Deja el túnel abierto. Esta ventana debe quedar abierta; Ctrl+C lo cierra.
#
# La URL del túnel rápido cambia cada vez que se abre: por eso este script la actualiza sola.
param(
    [switch]$SinPush,
    [string]$Mensaje = "Actualiza la URL del túnel de la API",
    [int]$Puerto = 8000
)

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
$archivoVercel = Join-Path $raiz "frontend\vercel.json"
$patronTunel = "https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com"

function Fallar([string]$texto) {
    Write-Host ""
    Write-Host $texto -ForegroundColor Red
    exit 1
}

# 1. Requisitos
if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Fallar "Falta cloudflared. Instálalo con:`n  winget install --id Cloudflare.cloudflared`nLuego cierra y abre la terminal y vuelve a ejecutar este script."
}
if (-not (Test-Path $archivoVercel)) { Fallar "No encuentro $archivoVercel. Ejecuta el script desde la carpeta del proyecto." }
try {
    Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$Puerto/health" -TimeoutSec 5 | Out-Null
} catch {
    Fallar "La API no responde en http://localhost:$Puerto/health. Levanta Docker primero:`n  docker compose up -d"
}

# 2. Túnel (a 127.0.0.1 y no a localhost: en Windows "localhost" puede ir primero a IPv6)
$registro = Join-Path $env:TEMP "ideator_tunel.log"
$salida = Join-Path $env:TEMP "ideator_tunel_salida.log"
Remove-Item $registro, $salida -ErrorAction SilentlyContinue
Write-Host "Abriendo el túnel hacia http://localhost:$Puerto ..."
$tunel = Start-Process cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$Puerto" `
    -RedirectStandardError $registro -RedirectStandardOutput $salida -NoNewWindow -PassThru

try {
    $url = $null
    for ($i = 0; $i -lt 60 -and -not $url; $i++) {
        Start-Sleep -Seconds 1
        if ($tunel.HasExited) { break }
        $texto = (Get-Content $registro -Raw -ErrorAction SilentlyContinue) + (Get-Content $salida -Raw -ErrorAction SilentlyContinue)
        if ($texto -match $patronTunel) { $url = $Matches[0] }
    }
    if (-not $url) {
        Get-Content $registro -Tail 15 -ErrorAction SilentlyContinue
        Fallar "No se obtuvo la URL del túnel (arriba, lo último que dijo cloudflared). Revisa tu conexión a internet."
    }
    Write-Host "Túnel abierto: $url" -ForegroundColor Green

    # Los primeros segundos el nombre nuevo todavía no existe en el DNS: se espera a que responda.
    $responde = $false
    for ($i = 0; $i -lt 20 -and -not $responde; $i++) {
        try { Invoke-WebRequest -UseBasicParsing "$url/health" -TimeoutSec 10 | Out-Null; $responde = $true }
        catch { Start-Sleep -Seconds 3 }
    }
    if ($responde) { Write-Host "La API responde por el túnel ($url/health)." -ForegroundColor Green }
    else { Write-Host "Aviso: la API todavía no responde por el túnel. Prueba $url/health en el navegador en un minuto." -ForegroundColor Yellow }

    # 3. vercel.json
    $contenido = [IO.File]::ReadAllText($archivoVercel)
    $nuevo = [regex]::Replace($contenido, "https://[A-Za-z0-9-]+\.trycloudflare\.com", $url)
    if ($nuevo -eq $contenido -and $contenido -notmatch [regex]::Escape($url)) {
        Fallar "No encontré la URL del túnel en frontend\vercel.json (debe estar en el reenvío de /api)."
    }
    [IO.File]::WriteAllText($archivoVercel, $nuevo)   # UTF-8 sin BOM
    Write-Host "frontend\vercel.json actualizado."

    # 4. Commit y push (solo ese archivo)
    if ($SinPush) {
        Write-Host "Sin push: súbelo tú cuando quieras (git commit -m ""$Mensaje"" -- frontend/vercel.json; git push)." -ForegroundColor Yellow
    } elseif ($nuevo -eq $contenido) {
        Write-Host "vercel.json ya tenía esta URL: no hace falta publicar de nuevo."
    } else {
        $rama = (git -C $raiz rev-parse --abbrev-ref HEAD).Trim()
        if ($rama -ne "main") {
            Write-Host "Aviso: estás en la rama '$rama'. Vercel publica en la URL principal solo lo que llega a 'main'." -ForegroundColor Yellow
        }
        git -C $raiz add frontend/vercel.json
        git -C $raiz commit -m $Mensaje -- frontend/vercel.json
        if ($LASTEXITCODE -ne 0) { Fallar "No se pudo hacer el commit de frontend/vercel.json." }
        git -C $raiz push
        if ($LASTEXITCODE -ne 0) { Fallar "No se pudo hacer push. Revisa tu sesión de GitHub y ejecuta: git push" }
        Write-Host "Push hecho: Vercel publicará la versión nueva en ~1 minuto." -ForegroundColor Green
    }

    # 5. Mantener el túnel
    Write-Host ""
    Write-Host "Listo. Deja esta ventana abierta mientras usen Ideator desde Vercel. Ctrl+C cierra el túnel." -ForegroundColor Cyan
    Wait-Process -Id $tunel.Id
} finally {
    if (-not $tunel.HasExited) { Stop-Process -Id $tunel.Id -ErrorAction SilentlyContinue }
}
