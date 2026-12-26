# Freefall MCP

[English](README.md)

Permite que um chat de IA use o seu computador e o [Freefall](https://github.com/walidboulanouar/freefall), o agente de tela, no **Windows, macOS e Linux**. Você aprova cada ação em uma janela na sua própria tela.

## Instalar

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.ps1 | iex
```

**macOS e Linux** (Terminal)

```bash
curl -fsSL https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.sh | sh
```

O instalador adiciona o [uv](https://docs.astral.sh/uv/), se você ainda não tiver, e depois o comando `freefall-mcp`. Não precisa de administrador. No Linux, instale também o `zenity` (ou `kdialog`), usado nas janelas de aprovação.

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
| Remover o Freefall MCP | `uv tool uninstall freefall-mcp` |

No Windows, feche os apps de chat que usam o Freefall MCP antes de atualizar. Rodar de novo o comando de instalação também atualiza.

## Segurança

- Cada comando, alteração de arquivo, app, página e tarefa mostra uma janela com o que vai acontecer. "Negar" é o padrão, e ficar sem resposta também significa não.
- Ler arquivos e ver a tela pedem permissão uma vez por conexão do chat.
- Chaves SSH, arquivos `.env`, perfis de navegador e gerenciadores de senhas ficam bloqueados para leitura, busca e escrita.
- Um comando aprovado tem todos os direitos do seu usuário, inclusive ler arquivos bloqueados nas outras ferramentas. Leia a janela antes de permitir.

Para liberar uma pasta ou um comando exato:

```bash
freefall-mcp allow-folder CAMINHO
freefall-mcp allow "git status"
```

A lista de ferramentas, as diferenças entre os sistemas e as configurações estão no [README em inglês](README.md).
