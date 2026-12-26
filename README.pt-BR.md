# Freefall MCP

[English](README.md)

Permite que um chat de IA use o seu computador e o [Freefall](https://github.com/walidboulanouar/freefall), o agente de tela, no **Windows, macOS e Linux**. Ele só pede sua aprovação antes de apagar ou pagar.

## Instalar

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.ps1 | iex
```

**macOS e Linux** (Terminal)

```bash
curl -fsSL https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.sh | sh
```

O instalador adiciona o [uv](https://docs.astral.sh/uv/), se você ainda não tiver, e depois o comando `freefall-mcp`. Não precisa de administrador. No Linux, instale também o `zenity` (ou `kdialog`), usado nas janelas que confirmam apagar e pagar.

Depois, abra um novo terminal e conecte o seu app de chat:

```bash
freefall-mcp setup claude-code      # ou: claude-desktop, cursor, codex, vscode
freefall-mcp setup                  # mostra a configuração para qualquer outro app MCP
```

Comandos e arquivos já funcionam. Para tarefas na tela, instale também o app Freefall:

```bash
freefall-mcp install-freefall
```

## Atualizar

| O quê | Comando |
|---|---|
| Freefall MCP | `freefall-mcp update` |
| App Freefall | `freefall-mcp install-freefall` |
| Verificar tudo | `freefall-mcp doctor` |

No Windows, feche os apps de chat que usam o Freefall MCP antes de atualizar. Rodar de novo o comando de instalação também atualiza.

## Desinstalar

1. Feche o app de chat e remova a conexão:

   | App de chat | Como |
   |---|---|
   | Claude Code | `claude mcp remove --scope user freefall-mcp` |
   | Codex | `codex mcp remove freefall-mcp` |
   | Claude Desktop, Cursor, VS Code | Apague a entrada `freefall-mcp` do arquivo de configuração MCP do app |

   No Claude Desktop, o arquivo é `claude_desktop_config.json` (Settings > Developer > Edit Config). No Cursor, é `.cursor/mcp.json` na sua pasta pessoal. No VS Code, use "MCP: Open User Configuration" na paleta de comandos.

2. Remova o programa e os dados dele (configurações, índice de busca e registro de decisões):

   **Windows** (PowerShell)

   ```powershell
   uv tool uninstall freefall-mcp
   Remove-Item -Recurse -Force "$HOME\.freefall-mcp"
   ```

   **macOS e Linux** (Terminal)

   ```bash
   uv tool uninstall freefall-mcp
   rm -rf ~/.freefall-mcp
   ```

   Para guardar suas configurações, pule a segunda linha.

3. O app Freefall é separado. Para remover também:
   - **Windows:** Configurações > Aplicativos > Aplicativos instalados > Freefall > Desinstalar
   - **macOS:** feche o Freefall e mova `Freefall.app` de Aplicativos para o Lixo
   - **Linux:** `rm ~/.local/bin/freefall`

O uv continua instalado, porque outros programas podem usá-lo.

## Segurança

- Só apagar e pagar pedem aprovação, em uma janela na sua tela. "Não" é o padrão, e ficar sem resposta também significa não. Todo o resto roda sem perguntar, inclusive comandos, alterações de arquivos e envio de mensagens.
- Essa verificação tem limites: ela lê o comando, os scripts de shell que ele executa e os scripts que a IA escreveu. Um programa que apaga arquivos por conta própria não pergunta.
- Chaves SSH, arquivos `.env` e perfis de navegador ficam bloqueados nas ferramentas de arquivo, mas um comando ainda pode ler qualquer arquivo que você possa ler.
- No Windows, o modo `drive` usa seu mouse e teclado reais em qualquer app. Aperte Esc duas vezes para parar.
- Para ser perguntado também em outras ações, use a opção `ask` descrita no README em inglês.

Para liberar uma pasta, ou um comando exato que nunca deve perguntar:

```bash
freefall-mcp allow-folder CAMINHO
freefall-mcp allow "git status"
```

## No chat do app Llama (Windows)

Você pode usar as ferramentas no chat que já tem no [app Llama](https://llama.app), em `127.0.0.1:9931`, sem abrir o segundo chat na porta 9932:

1. Rode `freefall-mcp chat` uma vez. Ele cria o `mcp.json` na pasta `.freefall-mcp` da sua pasta de usuário. Depois você pode fechar esse chat.
2. Na mesma pasta, crie o arquivo `llama-ui.json`, que ativa o MCP na página do chat:

   ```json
   {"enableMcp": true}
   ```

3. No app Llama, abra Settings > Llama > Custom Serve Arguments, coloque isto em uma única linha, com o seu nome de usuário, e salve:

   ```text
   --mcp-servers-config C:\Users\VOCE\.freefall-mcp\mcp.json --ui-config-file C:\Users\VOCE\.freefall-mcp\llama-ui.json
   ```

   O app reinicia o servidor e mantém a configuração.
4. Abra `http://127.0.0.1:9931` e peça: "Use the freefall_status tool to check my computer status." A página pergunta antes de usar a ferramenta.

Para verificar sem o chat, abra `http://127.0.0.1:9931/tools`: a página lista as ferramentas `freefall_`. Para desfazer, limpe o campo Custom Serve Arguments e salve.

- **Permissões:** as ferramentas podem rodar comandos e alterar arquivos, e o Freefall MCP em si só pergunta antes de apagar e pagar (veja [Segurança](#segurança)). Tenha cuidado ao escolher "sempre permitir" na página do chat e mantenha o servidor em `127.0.0.1`.
- **`has no argument 'conversation_id'`:** o Llama Chat adiciona esse valor a cada chamada, e versões antigas do Freefall MCP o recusavam. Rode `freefall-mcp update` e reinicie o app Llama.
- **Depois de atualizar,** reinicie o app Llama, porque um servidor em execução continua com a versão antiga.

A lista de ferramentas, as diferenças entre os sistemas e as configurações estão no [README em inglês](README.md).
