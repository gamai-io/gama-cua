$p = Join-Path $env:USERPROFILE 'gama_hc_daemon_v2.ps1'   # putanja do daemona
try {
  $txt = Get-Content -Raw $p
  $null = [ScriptBlock]::Create($txt)
  Write-Output "SYNTAX_OK"
} catch {
  Write-Output ("SYNTAX_ERR: " + $_.Exception.Message)
}
