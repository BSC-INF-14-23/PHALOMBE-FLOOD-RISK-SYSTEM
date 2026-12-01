$ports = @(5000, 5001, 5002, 5003)
foreach ($port in $ports) {
    try {
        $health = Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 2
        if ($health.api_schema -eq "gis-susceptibility-v2") {
            Write-Output $port
            exit 0
        }
    } catch { }
}

foreach ($port in $ports) {
    $listeners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $listeners) {
        Write-Output $port
        exit 0
    }
}

Write-Output 5004
