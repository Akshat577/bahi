"""The PowerShell connector that pushes a Bahi export into TallyPrime on the same PC (port 9000).

Served by GET /api/tally/connector.ps1 with the Bahi address filled in.
"""

CONNECTOR = r"""<#
Bahi -> TallyPrime sync. Pushes a period's ledgers and vouchers from Bahi into the company open in TallyPrime.

One-time setup in TallyPrime: F1 (Help) > Settings > Connectivity > Client/Server configuration:
  TallyPrime acts as = Both (or Server), Port = 9000. Then open the company you want to sync into.

Run in PowerShell on the PC where TallyPrime is open:
  powershell -ExecutionPolicy Bypass -File bahi-tally-sync.ps1 -Key bahi_tk_... -From 2025-04-01 -To 2026-03-31

Re-running for the same period updates the vouchers already sent (they carry a stable ID) instead of
duplicating them. Ledgers that already exist in Tally are left as they are.
Use -NoOpenings when the Tally company already has its own opening balances.
#>
param(
    [Parameter(Mandatory = $true)][string]$Key,
    [string]$From = "",
    [string]$To = "",
    [string]$Company = "",
    [string]$TallyUrl = "http://localhost:9000",
    [string]$BahiUrl = "__BAHI_URL__",
    [switch]$NoOpenings
)
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Fetch($part) {
    $q = "part=$part&date_from=$From&date_to=$To&company=$([uri]::EscapeDataString($Company))"
    if ($NoOpenings) { $q += "&openings=false" }
    $r = Invoke-WebRequest -Uri "$BahiUrl/api/tally/sync/export?$q" -Headers @{ "X-Tally-Key" = $Key } -UseBasicParsing
    return [System.Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
}

function Push($label, $xml) {
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($xml)
        $r = Invoke-WebRequest -Uri $TallyUrl -Method Post -Body $bytes -ContentType "text/xml; charset=utf-8" -UseBasicParsing
    } catch {
        Write-Host "Could not reach TallyPrime at $TallyUrl. Is it open, with a company loaded and port 9000 enabled?" -ForegroundColor Red
        exit 1
    }
    $text = $r.Content
    $n = @{}
    foreach ($tag in "CREATED", "ALTERED", "IGNORED", "ERRORS") {
        $m = [regex]::Matches($text, "<$tag>(\d+)</$tag>")
        $n[$tag] = ($m | ForEach-Object { [int]$_.Groups[1].Value } | Measure-Object -Sum).Sum
    }
    $errors = [regex]::Matches($text, "<LINEERROR>(.*?)</LINEERROR>") | ForEach-Object { $_.Groups[1].Value }
    $exists = @($errors | Where-Object { $_ -match "already exists" })
    $real = @($errors | Where-Object { $_ -notmatch "already exists" })
    Write-Host ("{0}: {1} created, {2} updated, {3} already in Tally" -f $label, $n.CREATED, $n.ALTERED, $exists.Count) -ForegroundColor Green
    foreach ($e in $real) { Write-Host "  Error: $e" -ForegroundColor Yellow }
    return $real.Count
}

Write-Host "Bahi -> TallyPrime ($TallyUrl)"
$bad = Push "Ledgers" (Fetch "masters")
$bad += Push "Vouchers" (Fetch "vouchers")
if ($bad -gt 0) { Write-Host "$bad item(s) need attention (see above)." -ForegroundColor Yellow; exit 2 }
Write-Host "Done." -ForegroundColor Green
"""
