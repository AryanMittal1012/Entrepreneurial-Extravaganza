param(
  [switch]$ConfigureKey,
  [ValidateSet("Gemini","OpenAI")][string]$Provider,
  [string]$PythonExecutable = "python",
  [string]$LibraryDirectory,
  [int]$Port = 8126
)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$stateDirectory = Join-Path $PSScriptRoot "var"
$null = New-Item -ItemType Directory -Force -Path $stateDirectory
$providerFile = Join-Path $stateDirectory "model-provider.txt"
if (!$Provider) {
  $Provider = if (Test-Path -LiteralPath $providerFile) { (Get-Content -LiteralPath $providerFile -Raw).Trim() } else { "OpenAI" }
}
$keyFile = if ($Provider -eq "Gemini") { "gemini-key.dpapi" } else { "model-key.dpapi" }
$protectedFile = Join-Path $stateDirectory $keyFile
if ($ConfigureKey) {
  $secret = Read-Host "$Provider API key (hidden)" -AsSecureString
  if (!$secret.Length) { throw "No key supplied" }
  try {
    $secret | ConvertFrom-SecureString | Set-Content -LiteralPath $protectedFile
    $Provider | Set-Content -LiteralPath $providerFile
  } finally {
    $secret.Dispose()
  }
  Write-Output "Stored the project key with Windows user encryption."
  return
}
if (Test-Path -LiteralPath $protectedFile) {
  $secret = (Get-Content -LiteralPath $protectedFile -Raw).Trim() | ConvertTo-SecureString
  $env:MODEL_API_KEY = [Net.NetworkCredential]::new("", $secret).Password
  $secret.Dispose()
  if ($Provider -eq "Gemini") {
    $env:MODEL_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
    $env:MODEL_NAME = "gemini-3.1-flash-lite"
  } else {
    $env:MODEL_BASE_URL = "https://api.openai.com/v1"
    $env:MODEL_NAME = "gpt-4o-mini"
  }
}
try {
  & $PythonExecutable -c "import sys; sys.path.insert(0,sys.argv[2]) if len(sys.argv)>2 else None; from manage import init; init(); from waitress import serve; from app import application; print('Local server ready on port '+sys.argv[1],flush=True); serve(application,host='127.0.0.1',port=int(sys.argv[1]),threads=4,max_request_body_size=7000000)" $Port $LibraryDirectory
  exit $LASTEXITCODE
} finally {
  Remove-Item Env:MODEL_API_KEY -ErrorAction SilentlyContinue
}
