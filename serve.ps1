# serve.ps1 -- Zero-dependency static file server for the standard checking tool (Windows PowerShell 5.1+)
#
# The app is now fully client-side: it reads the selected directory through browser
# File System Access API and never uploads files. This server only serves web/ assets.
# It is a minimal HTTP/1.1 server on a raw TcpListener, so it needs NO Python / Node /
# Anaconda / extra packages -- only the PowerShell that ships with Windows.
#
# Note: HttpListener would require an URL ACL reservation (admin rights), so we use a
# TcpListener bound to 127.0.0.1 instead. Loopback only -- nothing is exposed to the LAN.
#
# Usage:
#   powershell -NoProfile -Sta -ExecutionPolicy Bypass -File serve.ps1 [-Port 8765] [-NoOpen]
#
# IMPORTANT: this file is deliberately ASCII-only (no CJK comments, no path literals).
# Windows PowerShell 5.1 reads BOM-less scripts as ANSI; UTF-8 CJK bytes would then be
# mis-decoded and can swallow newlines, producing bogus parse errors. All paths are
# derived at runtime from $PSScriptRoot, so a non-ASCII project folder is fine.

param(
  [int]$Port = 8765,
  [string]$Root = (Join-Path $PSScriptRoot 'web'),
  [string]$DataRoot = '',
  [string]$Std = '',
  [switch]$SaveRoot,
  [switch]$NoOpen
)
# DataRoot / Std / SaveRoot are accepted for backward compatibility and ignored.

$ErrorActionPreference = 'Stop'

$rootFull = [IO.Path]::GetFullPath($Root).TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
if ([string]::IsNullOrEmpty($rootFull)) { $rootFull = [IO.Path]::GetPathRoot($Root) }
if (-not (Test-Path -LiteralPath $rootFull -PathType Container)) {
  Write-Host "Root not found: $rootFull" -ForegroundColor Red
  exit 1
}

# Content types used by this project (anything else falls back to octet-stream).
# .js MUST be text/javascript, otherwise the browser refuses to run ES modules.
$MIME = @{
  '.html' = 'text/html; charset=utf-8'
  '.htm'  = 'text/html; charset=utf-8'
  '.wasm' = 'application/wasm'
  '.js'   = 'text/javascript; charset=utf-8'
  '.mjs'  = 'text/javascript; charset=utf-8'
  '.css'  = 'text/css; charset=utf-8'
  '.json' = 'application/json; charset=utf-8'
  '.txt'  = 'text/plain; charset=utf-8'
  '.md'   = 'text/plain; charset=utf-8'
  '.png'  = 'image/png'
  '.jpg'  = 'image/jpeg'
  '.jpeg' = 'image/jpeg'
  '.webp' = 'image/webp'
  '.gif'  = 'image/gif'
  '.bmp'  = 'image/bmp'
  '.svg'  = 'image/svg+xml'
  '.ico'  = 'image/x-icon'
  '.pdf'  = 'application/pdf'
  '.cub'  = 'text/plain; charset=utf-8'
  '.cube' = 'text/plain; charset=utf-8'
  '.xyz'  = 'text/plain; charset=utf-8'
  '.pdb'  = 'text/plain; charset=utf-8'
  '.mol'  = 'text/plain; charset=utf-8'
  '.mol2' = 'text/plain; charset=utf-8'
  '.cif'  = 'text/plain; charset=utf-8'
  '.crd'  = 'text/plain; charset=utf-8'
  '.vasp' = 'text/plain; charset=utf-8'
  '.log'  = 'text/plain; charset=utf-8'
  '.out'  = 'text/plain; charset=utf-8'
}

function Send-Text($stream, [int]$code, [string]$text, [string]$ctype) {
  $body = [Text.Encoding]::UTF8.GetBytes($text)
  $reason = 'Error'
  if ($code -eq 200) { $reason = 'OK' }
  elseif ($code -eq 403) { $reason = 'Forbidden' }
  elseif ($code -eq 404) { $reason = 'Not Found' }
  elseif ($code -eq 405) { $reason = 'Method Not Allowed' }
  $head = "HTTP/1.1 $code $reason`r`n" +
          "Content-Type: $ctype`r`n" +
          "Content-Length: $($body.Length)`r`n" +
          "Cache-Control: no-cache`r`n" +
          "Connection: close`r`n`r`n"
  $hb = [Text.Encoding]::ASCII.GetBytes($head)
  $stream.Write($hb, 0, $hb.Length)
  $stream.Write($body, 0, $body.Length)
  $stream.Flush()
}

# Get-Extension: small helper so the MIME lookup stays readable
function Get-Extension([string]$file) {
  return [IO.Path]::GetExtension($file).ToLower()
}

$listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $Port)
try {
  $listener.Start()
} catch {
  Write-Host "Cannot listen on 127.0.0.1:$Port -- port busy? Try -Port 8010. ($($_.Exception.Message))" -ForegroundColor Red
  exit 1
}

$url = "http://127.0.0.1:$Port/"
Write-Host ''
Write-Host "  Standard checking tool (front-end only)" -ForegroundColor Cyan
Write-Host "  serving : $rootFull"
Write-Host "  open    : $url"
Write-Host "  stop    : Ctrl+C"
Write-Host ''
if (-not $NoOpen) {
  try { Start-Process $url | Out-Null }
  catch { Write-Host "Cannot open browser automatically; visit $url manually" -ForegroundColor Yellow }
}

$buffer = New-Object byte[] 65536

try {
  while ($true) {
    $client = $listener.AcceptTcpClient()
    $client.NoDelay = $true
    $stream = $client.GetStream()
    try {
      # ---- read request line + headers (drain until the blank line) ----
      $reader = New-Object System.IO.StreamReader($stream, [Text.Encoding]::ASCII, $false, 8192, $true)
      $requestLine = $reader.ReadLine()
      if ([string]::IsNullOrWhiteSpace($requestLine)) { continue }
      while ($true) {
        $h = $reader.ReadLine()
        if ($null -eq $h) { break }
        if ($h -eq '') { break }
      }

      $parts = $requestLine.Split(' ')
      if ($parts.Length -lt 2) { continue }
      $method = $parts[0].ToUpper()
      $target = $parts[1]

      if ($method -ne 'GET' -and $method -ne 'HEAD') {
        Send-Text $stream 405 'Method Not Allowed' 'text/plain; charset=utf-8'
        Write-Host "405 $method $target"
        continue
      }

      $path = $target.Split('?')[0]
      $path = [Uri]::UnescapeDataString($path)
      if ($path -eq '/' -or $path -eq '') { $path = '/index.html' }

      $rel = $path.TrimStart('/')
      $rel = $rel.Replace('/', [IO.Path]::DirectorySeparatorChar)
      $full = [IO.Path]::GetFullPath((Join-Path $rootFull $rel))

      # path traversal guard: the resolved absolute path must stay inside the root
      if (-not ($full -eq $rootFull -or $full.StartsWith($rootFull + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase))) {
        Send-Text $stream 403 'Forbidden' 'text/plain; charset=utf-8'
        Write-Host "403 $target"
        continue
      }
      if (Test-Path -LiteralPath $full -PathType Container) {
        # Directory listing: regress_2d_cif / regress_bz_kpath fetch the directory page for .cif links
        $items = Get-ChildItem -LiteralPath $full | Sort-Object Name
        $body = New-Object System.Text.StringBuilder
        [void]$body.Append('<!doctype html><meta charset="utf-8"><h1>Index of ').Append($path).Append('</h1><ul>')
        foreach ($it in $items) {
          $href = [uri]::EscapeDataString($it.Name)
          if ($it.PSIsContainer) { $href += '/' }
          [void]$body.Append('<li><a href="').Append($href).Append('">').Append([System.Net.WebUtility]::HtmlEncode($it.Name)).Append('</a></li>')
        }
        [void]$body.Append('</ul>')
        Send-Text $stream 200 $body.ToString() 'text/html; charset=utf-8'
        Write-Host "200 $target (dir)"
        continue
      }
      if (-not (Test-Path -LiteralPath $full -PathType Leaf)) {
        Send-Text $stream 404 "Not Found: $path" 'text/plain; charset=utf-8'
        Write-Host "404 $target"
        continue
      }

      $ctype = $MIME[(Get-Extension $full)]
      if (-not $ctype) { $ctype = 'application/octet-stream' }

      $fs = [IO.File]::Open($full, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
      try {
        $len = $fs.Length
        $head = "HTTP/1.1 200 OK`r`n" +
                "Content-Type: $ctype`r`n" +
                "Content-Length: $len`r`n" +
                "Cache-Control: no-cache`r`n" +
                "Connection: close`r`n`r`n"
        $hb = [Text.Encoding]::ASCII.GetBytes($head)
        $stream.Write($hb, 0, $hb.Length)
        if ($method -eq 'GET') {
          while (($n = $fs.Read($buffer, 0, $buffer.Length)) -gt 0) {
            $stream.Write($buffer, 0, $n)
          }
        }
        $stream.Flush()
        $kb = [math]::Round($len / 1KB, 1)
        Write-Host ("200 {0} ({1} KB)" -f $target, $kb)
      } finally {
        $fs.Dispose()
      }
    } catch {
      # client aborted early (refresh / cancel) raises an IO exception -- ignore it
    } finally {
      try { $client.Close() } catch { }
    }
  }
} finally {
  $listener.Stop()
  Write-Host ''
  Write-Host 'server stopped'
}
