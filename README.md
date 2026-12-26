# Freefall MCP

[Português](README.pt-BR.md)

Lets an AI chat use your computer, and [Freefall](https://github.com/walidboulanouar/freefall), the screen agent, on **Windows, macOS and Linux**. You approve what it does in a dialog on your own screen.

## Install

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.ps1 | iex
```

**macOS and Linux** (Terminal)

```bash
curl -fsSL https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.sh | sh
```

The installer adds [uv](https://docs.astral.sh/uv/) if you do not have it, then the `freefall-mcp` command. It needs no administrator rights. On Linux, also install `zenity` (or `kdialog`) for the approval dialogs.

Then open a new terminal and connect your chat app:

```bash
freefall-mcp setup claude-code      # or: claude-desktop, cursor, codex, vscode
freefall-mcp setup                  # shows the entry for any other MCP app
```

Commands and files work right away. For tasks on the screen, install the Freefall app too:

```bash
freefall-mcp install-freefall
```

## Update

| What | Command |
|---|---|
| Freefall MCP | `freefall-mcp update` |
| The Freefall app | `freefall-mcp install-freefall` |
| Check everything | `freefall-mcp doctor` |

On Windows, close the chat apps that use Freefall MCP before you update. Running the install command again also updates.

## Uninstall

1. Close your chat app and remove the connection:

   | Chat app | How |
   |---|---|
   | Claude Code | `claude mcp remove --scope user freefall-mcp` |
   | Codex | `codex mcp remove freefall-mcp` |
   | Claude Desktop, Cursor, VS Code | Delete the `freefall-mcp` entry from the app's MCP settings file |

   Claude Desktop's file is `claude_desktop_config.json` (Settings > Developer > Edit Config). Cursor's is `.cursor/mcp.json` in your home folder. In VS Code, run "MCP: Open User Configuration" from the Command Palette.

2. Remove the program and its data (settings, search index and decision log):

   **Windows** (PowerShell)

   ```powershell
   uv tool uninstall freefall-mcp
   Remove-Item -Recurse -Force "$HOME\.freefall-mcp"
   ```

   **macOS and Linux** (Terminal)

   ```bash
   uv tool uninstall freefall-mcp
   rm -rf ~/.freefall-mcp
   ```

   To keep your settings for later, skip the second line.

3. The Freefall app is separate. To remove it too:
   - **Windows:** Settings > Apps > Installed apps > Freefall > Uninstall
   - **macOS:** quit Freefall and move `Freefall.app` from Applications to the Trash
   - **Linux:** `rm ~/.local/bin/freefall`

uv stays installed, because other programs may use it.

## What the AI can do

| Tool | What it does |
|---|---|
| `status` | System, shell, folders, Freefall state |
| `run_command` | Any command in PowerShell, bash or zsh. Slow ones continue in the background |
| `job`, `stop` | Read, search or stop a running job |
| `find` | Search files by name and content through a local index |
| `read`, `write` | Read text, images and folders; create and edit text files |
| `open` | Open a web page, file, folder or app |
| `run_task` | Give Freefall a task: `dry-run`, `guide`, `background` or `drive` |
| `screen` | See Freefall's picture of the screen, or ask a question about it |
| `act` | Send clicks, typing and shortcuts through Freefall's safety checks |

What Freefall offers differs by system, because its Windows and Linux versions are previews:

| | macOS app | Windows, Linux |
|---|---|---|
| `dry-run`, `guide` | yes | yes |
| `background` | yes | yes, in one app (`app` is required) |
| `drive` (real mouse) | yes, after you allow it in Freefall | no |
| `screen` | any time | while a task runs |
| `act` | any time | no; use `run_task` |

## Safety

- **You decide.** Every command, file change, app, page and task shows a dialog with exactly what will happen. "Deny" is the default, and no answer means no. Reading files and seeing the screen ask once per chat connection.
- **Secrets stay out.** SSH keys, `.env` files, browser profiles, password managers and similar files are blocked for `read`, `find` and `write`. Commands do not receive environment variables that look like tokens or passwords.
- **Limited folders.** `read`, `find` and `write` work in your home folder, including through links. Add one with `freefall-mcp allow-folder PATH`.
- **Freefall keeps its own safety.** Its confirmations and Esc twice still apply.
- **Local record.** Every decision is written to `~/.freefall-mcp/audit.jsonl`. Nothing is sent anywhere by this program.

An approved command runs with your user's full rights, so it can do anything you can, including reading files that `read` blocks. Read the dialog before you allow it. What the tools return goes to the AI model of your chat.

### Settings

`~/.freefall-mcp/config.json` is yours to edit; the AI's file tools cannot open it. Restart the chat app after a change.

```json
{
  "roots": ["~", "D:/Work"],
  "allow_commands": ["git status"],
  "auto_approve": ["read"],
  "pass_env": ["GH_TOKEN"],
  "approval_timeout": 90,
  "max_output": 4000
}
```

- `allow_commands`: exact commands that run without asking, in any allowed folder. `freefall-mcp allow "git status"` adds one.
- `auto_approve`: kinds that never ask: `read`, `screen`, `write`, `command`, `open`, `task`, `act`. Adding `command` lets the AI run anything without asking.
- `freefall_path`, `freefall_port`: only for an unusual Freefall installation.

## How it saves tokens and time

- Eleven tools with short descriptions, about 900 tokens in total.
- Long output keeps its start and end; the rest stays in the job, searchable with `grep`. Colors, progress bars and repeated lines are removed.
- The search index holds word positions, not copies of your files, and updates only what changed. It ignores accents and skips folders such as `node_modules`.
- `screen` can answer a question instead of sending a picture, and does not resend an unchanged one.
- Errors come with a `Fix:` line, and common argument mistakes are corrected, so small models recover by themselves.

## Local chat with llama.cpp

With `llama` on your PATH, `Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M` downloaded and a Llama server on `127.0.0.1:9931` for Freefall:

```bash
freefall-mcp chat
```

It opens a chat on `127.0.0.1:9932` with these tools. The old `start_freefall_browser_chat.py` still works.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The tests run on Windows, macOS and Linux for every pull request.
