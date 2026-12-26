# Install or update Freefall MCP on Windows:
#
#   irm https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.ps1 | iex
#
# Add the Freefall app too: set $env:FREEFALL_MCP_WITH_FREEFALL = 1 first.
# FREEFALL_MCP_SOURCE installs from another folder or URL.
& {
    $ErrorActionPreference = 'Stop'
    $source = $env:FREEFALL_MCP_SOURCE
    if (-not $source) { $source = 'https://github.com/ramonck/freefall-mcp/archive/refs/heads/main.zip' }
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"

    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Write-Host 'Installing uv, which manages the program and its Python...'
        $installer = Invoke-RestMethod 'https://astral.sh/uv/install.ps1'
        & powershell -NoProfile -ExecutionPolicy Bypass -Command $installer
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv could not be installed.' }
    }

    # uv writes its progress to stderr, which Windows PowerShell would treat as a failure.
    $ErrorActionPreference = 'Continue'
    & uv tool install --python 3.12 --force --refresh --reinstall $source
    if ($LASTEXITCODE) { throw 'The installation did not finish. Close chat apps that use Freefall MCP, then retry.' }
    & uv tool update-shell
    $program = Join-Path (& uv tool dir --bin) 'freefall-mcp.exe'
    if ($env:FREEFALL_MCP_WITH_FREEFALL) { & $program install-freefall }
    & $program doctor
    Write-Host "`nNext: open a new terminal and connect your chat app with: freefall-mcp setup"
    $global:LASTEXITCODE = 0
}
