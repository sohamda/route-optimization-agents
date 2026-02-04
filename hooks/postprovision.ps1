# Post-provisioning setup for Windows
$ErrorActionPreference = "Stop"

Write-Host "=== Post-provisioning setup ===" -ForegroundColor Cyan

# Load environment variables from azd
Write-Host "Loading azd environment variables..."
$envOutput = azd env get-values
foreach ($line in $envOutput -split "`n") {
    if ($line -match "^([^=]+)=(.*)$") {
        $key = $matches[1]
        $value = $matches[2] -replace '^"', '' -replace '"$', ''
        [Environment]::SetEnvironmentVariable($key, $value, "Process")
    }
}

Write-Host ""
Write-Host "=== Deployment Summary ===" -ForegroundColor Green
Write-Host "Resource Group:    $env:AZURE_RESOURCE_GROUP"
Write-Host "OpenAI Endpoint:   $env:AZURE_OPENAI_ENDPOINT"
Write-Host "OpenAI Deployment: $env:AZURE_OPENAI_DEPLOYMENT"
Write-Host "Function App:      $env:AZURE_FUNCTION_NAME"
Write-Host "Function URI:      $env:AZURE_FUNCTION_URI"
Write-Host "AI Hub:            $env:AZURE_AI_HUB_NAME"
Write-Host "AI Project:        $env:AZURE_AI_PROJECT_NAME"
Write-Host ""
Write-Host "=== API Endpoints ===" -ForegroundColor Green
Write-Host "Health Check:      $env:AZURE_FUNCTION_URI/api/health"
Write-Host "Optimize Routes:   $env:AZURE_FUNCTION_URI/api/optimize-routes"
Write-Host "Get Drivers:       $env:AZURE_FUNCTION_URI/api/drivers"
Write-Host "Get Route:         $env:AZURE_FUNCTION_URI/api/routes/{driver_id}"
Write-Host ""
Write-Host "=== Test Command ===" -ForegroundColor Yellow
Write-Host "Invoke-RestMethod -Uri '$env:AZURE_FUNCTION_URI/api/optimize-routes' ``"
Write-Host "  -Method POST ``"
Write-Host "  -ContentType 'application/json' ``"
Write-Host "  -Body '{`"driver_id`": `"D001`", `"reason`": `"called in sick`"}'"
Write-Host ""
# === Frontend Configuration ===
Write-Host ""
Write-Host "=== Configuring Frontend ===" -ForegroundColor Cyan

# Enable CORS on Function App
Write-Host "Enabling CORS on Function App..."
az functionapp cors add --resource-group $env:AZURE_RESOURCE_GROUP --name $env:AZURE_FUNCTION_NAME --allowed-origins "*" 2>$null
Write-Host "CORS enabled for all origins"

# Get Function App key
Write-Host "Retrieving Function App key..."
$functionKey = az functionapp keys list --resource-group $env:AZURE_RESOURCE_GROUP --name $env:AZURE_FUNCTION_NAME --query "functionKeys.default" -o tsv 2>$null

if ($functionKey) {
    # Create frontend config file
    $configPath = Join-Path $PSScriptRoot ".." "src" "frontend" "config.local.js"
    $configContent = @"
window.API_CONFIG = {
    baseUrl: '$env:AZURE_FUNCTION_URI',
    apiKey: '$functionKey'
};
"@
    
    Set-Content -Path $configPath -Value $configContent
    Write-Host "Frontend config created at: src/frontend/config.local.js" -ForegroundColor Green
    Write-Host "API URL: $env:AZURE_FUNCTION_URI" -ForegroundColor Gray
    Write-Host "API Key: $($functionKey.Substring(0, 10))..." -ForegroundColor Gray
} else {
    Write-Host "Warning: Could not retrieve function key" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Post-provisioning complete!" -ForegroundColor Cyan
