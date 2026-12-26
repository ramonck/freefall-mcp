# Freefall MCP for Llama Chat on Windows

Connect local Qwen in Llama Chat to two Windows tools:

- `freefall_open_page` opens an HTTP(S) page in the default browser after you confirm the URL.
- `freefall_preview_task` asks Freefall to inspect a window, explain what to do, or preview a task in Guide or Dry-run mode. The preview requests capture consent and uses local Qwen. It does not post clicks or keystrokes.

This community connector uses Freefall's installed Windows client for previews and Windows' default browser handler for links.

## Requirements

- Windows with Freefall installed and its bundled Python available.
- A `llama` build with server-side stdio MCP support (`--mcp-servers-config`).
- `Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M` already downloaded in Llama.
- The regular Llama server running on `127.0.0.1:9931` for Freefall to use during previews. The connector-enabled chat runs on `127.0.0.1:9932`.

## Setup

Open PowerShell in this folder. Generate the machine-specific MCP configuration and launch chat:

```powershell
$python = Join-Path $env:ProgramFiles 'Freefall/brain/python/python.exe'
$connector = (Resolve-Path './freefall_browser_mcp.py').Path
$config = @{
    mcpServers = @{
        freefall = @{
            command = $python
            args = @('-I', '-B', $connector)
            timeout_ms = 300000
        }
    }
}
$path = Join-Path (Get-Location) 'mcp.json'
[IO.File]::WriteAllText($path, ($config | ConvertTo-Json -Depth 8), [Text.UTF8Encoding]::new($false))
& $python -I -B ./start_freefall_browser_chat.py
```

Keep both Llama servers bound to loopback. `mcp.json` contains local paths and is ignored by Git.

## Examples

- Attach an image, then ask: “Read the URL in this image and open that exact page with Freefall.” Confirm the URL shown in the Windows dialog.
- With Notepad open, ask: “Use Freefall to preview how to add a heading to my `notepad` document.”
- Ask: “Use Freefall Guide mode to explain how to find the print settings in `excel`.”

The launcher reuses its chat server if it is already running. Startup diagnostics are written locally to `llama-chat.log`.
