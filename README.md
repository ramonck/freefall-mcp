# Freefall MCP

[Português](README.pt-BR.md)

Lets an AI chat use your computer, and [Freefall](https://github.com/walidboulanouar/freefall), the screen agent, on **Windows, macOS and Linux**. It asks you only before it deletes or pays.

## Install

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.ps1 | iex
```

**macOS and Linux** (Terminal)

```bash
curl -fsSL https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.sh | sh
```

The installer adds [uv](https://docs.astral.sh/uv/) if you do not have it, then the `freefall-mcp` command. It needs no administrator rights. On Linux, also install `zenity` (or `kdialog`) for the dialogs that confirm deleting and paying.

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
| `drive` (real mouse, any app) | yes, after you allow it in Freefall | Windows: yes. Linux: no |
| `screen` | any time | while a task runs |
| `act` | any time | no; use `run_task` |

## Safety

- **Deleting and paying ask first.** A dialog on your screen shows the command or step. "No" is the default, and no answer means no. Everything else runs without a question, including commands, file changes, sending messages and seeing the screen.
- **The check has limits.** It reads the command, the shell scripts it runs and scripts the AI wrote. It cannot see inside other programs, so a program that deletes files by itself does not ask. Commands that hide what they run always ask.
- **On the screen,** Freefall decides which steps are risky and Freefall MCP passes deletions, payments and steps it cannot identify to you. In the Mac app, Freefall shows its own confirmations, which you set there. In `background` mode on Windows and Linux, Freefall refuses risky steps instead of asking.
- **Secrets stay out of the file tools.** SSH keys, `.env` files, browser profiles and similar files are blocked for `read`, `find` and `write`, which work in your home folder. Commands do not receive environment variables that look like tokens. A command can still read any file you can.
- **Drive mode on Windows** uses your real mouse and keyboard and sees the whole screen. It does not start while a password manager window is open. Press Esc twice to stop.
- **Local record.** Every action is written to `~/.freefall-mcp/audit.jsonl`. Nothing is sent anywhere by this program.

What the tools return goes to the AI model of your chat. A web page or file can contain text that tries to trick the AI, so connect only chats and models you trust, and use the `ask` setting for more control.

### Settings

`~/.freefall-mcp/config.json` is yours to edit; the AI's file tools cannot open it. Restart the chat app after a change.

```json
{
  "roots": ["~", "D:/Work"],
  "allow_commands": ["git status"],
  "ask": ["delete", "pay", "command"],
  "pass_env": ["GH_TOKEN"],
  "approval_timeout": 90,
  "max_output": 4000
}
```

- `allow_commands`: exact commands that never ask, in any allowed folder, even if they delete. `freefall-mcp allow "git status"` adds one.
- `ask`: what needs your approval. The default is `delete` and `pay`; you can add `command`, `write`, `open`, `task`, `act`, `read` and `screen`.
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

### In the Llama app's own chat (Windows)

You can also use the tools in the chat you already have in the [Llama app](https://llama.app), on `127.0.0.1:9931`, without the second chat on 9932:

1. Run `freefall-mcp chat` once. It creates `mcp.json` in the `.freefall-mcp` folder of your home folder. You can close that chat afterwards.
2. In the same folder, create `llama-ui.json`, which turns MCP on in the chat page:

   ```json
   {"enableMcp": true}
   ```

3. In the Llama app, open Settings > Llama > Custom Serve Arguments, enter this on one line with your user name, and save:

   ```text
   --mcp-servers-config C:\Users\YOU\.freefall-mcp\mcp.json --ui-config-file C:\Users\YOU\.freefall-mcp\llama-ui.json
   ```

   The app restarts its server and keeps the setting.
4. Open `http://127.0.0.1:9931` and ask: "Use the freefall_status tool to check my computer status." The page asks before it uses the tool.

To check without the chat, open `http://127.0.0.1:9931/tools`: it lists the `freefall_` tools. To undo, clear Custom Serve Arguments and save.

- **Permissions:** the tools can run commands and change files, and Freefall MCP itself asks only before deleting and paying (see [Safety](#safety)). Choose "always allow" in the chat page with care, and keep the server on `127.0.0.1`.
- **`has no argument 'conversation_id'`:** Llama Chat adds this value to every tool call, and older versions of Freefall MCP refused it. Run `freefall-mcp update`, then restart the Llama app.
- **After an update,** restart the Llama app, because a running server keeps the old version.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The tests run on Windows, macOS and Linux for every pull request.
