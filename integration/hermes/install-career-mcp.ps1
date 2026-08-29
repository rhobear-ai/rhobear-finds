param([string]$HermesConfig = "$env:LOCALAPPDATA\hermes\config.yaml")
$root = 'C:\Users\slang\OneDrive\Desktop\_Active\jobhunt'
if (!(Test-Path -LiteralPath $HermesConfig)) { throw "Hermes config not found: $HermesConfig" }
$raw = Get-Content -LiteralPath $HermesConfig -Raw
if ($raw -match 'career_mcp') { Write-Output 'career MCP already registered'; exit 0 }
$entry = "`n  career:`n    command: python`n    args: ['-m', 'jobhunt.career_mcp']`n    cwd: '$root'`n"
if ($raw -notmatch '(?m)^mcp_servers:\s*$') { $raw += "`nmcp_servers:`n" }
$raw = $raw -replace '(?m)^mcp_servers:\s*$', "mcp_servers:`n$entry"
[IO.File]::WriteAllText($HermesConfig, $raw)
Write-Output 'career MCP registered; restart Hermes gateway to load it'
