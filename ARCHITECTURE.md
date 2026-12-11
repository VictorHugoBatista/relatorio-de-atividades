# Arquitetura do relatorio-de-atividades

O projeto lê o histórico de trabalho de uma pessoa num repositório (commits, PRs, issues, comentários, reviews, pedidos ao Claude Code e movimentos do git local), agrupa por dia e, opcionalmente, pede ao `claude -p` uma frase por dia no formato de planilha de horas.

Este documento descreve o que existe hoje. Para uso e instalação, veja o [README.md](README.md).

## Organização de arquivos

```
relatorio-de-atividades/
├── src/relatorio_de_atividades/
│   ├── __init__.py     versão do pacote
│   ├── __main__.py     entrada do `python -m` (chama cli.main)
│   ├── cli.py          argumentos, datas, worktrees, chamada ao claude -p, checagem de palavras
│   ├── coletor.py      as três fontes (git, GitHub, sessões) e a renderização em Markdown
│   └── config.py       Config, carregamento do TOML e montagem da instrução ao modelo
├── tests/
│   └── test_coletor.py testes com repositório git temporário e pastas de sessão falsas
├── skill/
│   └── SKILL.md        skill do Claude Code que chama o comando com --bruto
├── config.example.toml modelo da configuração pessoal (cópia fica fora do repo)
├── pyproject.toml      metadados, script `relatorio-de-atividades`, pytest
└── README.md
```

Fora do repo, a instalação local usa dois arquivos que não são versionados aqui:

- `~/.local/bin/relatorio-semana`: atalho de uma linha que chama `python3 -m relatorio_de_atividades` com o `src/` no PYTHONPATH.
- `~/.config/relatorio-de-atividades/config.toml`: configuração pessoal (tom de escrita, exemplos, padrões de pasta de sessão). Nunca entra no repo.

## Componentes

```mermaid
flowchart LR
    W["relatorio-semana<br/>(atalho em ~/.local/bin)"] --> M["__main__.py"]
    M --> CLI["cli.py<br/>argumentos, datas,<br/>worktrees, claude -p"]
    CLI --> CFG["config.py<br/>Config + TOML"]
    CLI --> COL["coletor.py<br/>coletar()"]
    COL --> GIT["git<br/>log --all, reflog"]
    COL --> GH["gh CLI<br/>PRs, issues, eventos"]
    COL --> SES["~/.claude/projects<br/>sessões .jsonl"]
    COL --> MD["Markdown por dia"]
    CLI -->|"sem --bruto"| CL["claude -p<br/>(modelo da config)"]
    MD -->|"--bruto: imprime"| OUT["stdout"]
    MD --> CL
    CL --> OUT
```

Cada módulo tem uma responsabilidade:

- **cli.py** é a única parte que conhece o `claude -p`, as opções de linha de comando e a ordem das etapas.
- **coletor.py** não sabe de modelo nem de configuração. Recebe datas, autor e padrões, e devolve Markdown. Pode ser usado sem o CLI.
- **config.py** não chama nada externo. Só lê o TOML e monta o texto de instrução.

## Fluxo de uma execução

```mermaid
sequenceDiagram
    participant U as Usuário
    participant CLI as cli.main
    participant CFG as config
    participant COL as coletor.coletar
    participant C as claude -p

    U->>CLI: relatorio-semana --dia ontem
    CLI->>CFG: carregar(config.toml)
    CLI->>CLI: raiz do repo + worktrees fora dele
    CLI->>CLI: intervalo(desde, ate)
    CLI->>COL: coletar(projeto, desde, ate, ...)
    COL-->>CLI: Markdown com um bloco por dia
    alt --bruto
        CLI-->>U: coleta bruta
    else texto com modelo
        CLI->>C: instrução + coleta
        C-->>CLI: uma linha por dia
        opt humanizar (padrão)
            CLI->>C: guia humanizer-pt-br + linhas
            C-->>CLI: linhas revisadas
        end
        loop até 2 pedidos de encurtamento
            CLI->>CLI: linhas com mais de max_palavras
            CLI->>C: pede para encurtar só essas
        end
        CLI-->>U: texto final (aviso no stderr se ainda passar)
    end
```

## As três fontes

Todas filtram pelo dia local da máquina, e nenhuma depende de dados fora do período.

| Fonte | Como é lida | O que entra |
|---|---|---|
| git | `git log --all --no-merges --author=...` e `git reflog` | commits do autor (sem repetir o mesmo assunto em branches diferentes) e checkouts, merges e pulls do reflog |
| GitHub | `gh pr list`, `gh issue list` e `gh api users/<login>/events` | PRs abertos e mergeados, issues, comentários, reviews, fechamentos e pushes no repo do projeto |
| sessões | arquivos `.jsonl` em `~/.claude/projects/<pasta>/` | pedidos do usuário (não sidechain, não meta, sem comandos internos) |

As pastas de sessão são escolhidas por `pastas_de_sessao()`: a pasta codificada do projeto, a de cada worktree fora do repo e os padrões de `[sessoes].padroes_pasta` com `{nome}`.

A data de modificação do `.jsonl` só serve para pular arquivos antigos. O filtro de verdade é o timestamp de cada mensagem.

## Configuração

`Config` tem os campos abaixo, todos com padrão no código:

| Campo | Padrão | Função |
|---|---|---|
| `modelo` | `sonnet` | modelo do `claude -p` |
| `instrucoes` | texto genérico em pt-BR | regras de escrita; substitui o padrão inteiro |
| `exemplos` | vazio | exemplos de tom, anexados à instrução |
| `avisar_dia_util_vazio` | `false` | pede uma linha se um dia útil ficou sem nada |
| `humanizar` | `true` | revisa as linhas com o guia humanizer-pt-br antes da checagem de palavras |
| `max_palavras` | `30` | limite por linha de frase |
| `padroes_pasta` | vazio | padrões extras de pasta de sessão, com `{nome}` |

O caminho padrão é `$XDG_CONFIG_HOME/relatorio-de-atividades/config.toml`, ou `~/.config/...`. `--config` troca o arquivo.

## Revisão pelo humanizer-pt-br

`humanizer_pt_br.md` é a cópia do guia de github.com/mackswendhell/humanizer-pt-br (MIT, licença em `LICENSE-humanizer-pt-br`; o commit copiado está na primeira linha). Depois da primeira resposta, `prompt_humanizar()` manda o guia e as linhas ao `claude -p` com regras que vencem o guia: mesmo formato e datas, nada de fato novo nem personalidade, o limite de palavras e só as linhas na resposta. A checagem de palavras roda depois, sobre o texto revisado. `--sem-humanizar` ou `humanizar = false` pulam a etapa; `--guia-humanizer` imprime o guia, para a skill usar no caminho `--bruto`.

A revisão custa uma chamada a mais ao `claude -p`, com o guia inteiro (cerca de 25 KB) no prompt.

## Checagem de palavras

Depois da primeira resposta do modelo, `linhas_longas()` marca as linhas que começam com `**` e passam de `max_palavras`. Se houver alguma, `cli.main` pede ao modelo que encurte só essas, até duas vezes. Se a linha continuar longa, o texto é impresso assim mesmo e um aviso vai para o stderr.

A mesma volta junta as linhas que repetem a data (`datas_repetidas()`): o modelo às vezes escreve uma linha por ação quando o pedido é de um dia só. O pedido de ajuste leva as duas correções juntas.

O limite é por tentativa de encurtamento, não garantido. O modelo nem sempre obedece, e o código não corta o texto à força.

## Testes

`tests/test_coletor.py` tem 16 testes. Eles criam um repositório git temporário com commits de um autor de teste, montam pastas de sessão falsas em um diretório temporário e não chamam `gh` nem `claude`. Rodar com:

```bash
PYTHONPATH=src python3 -m pytest
```

O caminho de `claude -p` e o de `gh` ficam fora dos testes.

## Limitações conhecidas

- A API de eventos do GitHub guarda cerca de 90 dias e 300 eventos. Para períodos mais antigos, valem só commits e sessões.
- O formato de `~/.claude/projects/*.jsonl` é interno do Claude Code e pode mudar sem aviso. Os campos usados são `type`, `timestamp`, `isSidechain`, `isMeta` e `message.content`.
- `rodar()` engole erros de subprocesso e devolve texto vazio. Um `git` ou `gh` que falhou aparece como "sem atividade", não como erro.
- O limite de palavras depende do modelo obedecer. Não há corte forçado.
- Os exemplos de frase e o tom pertencem à configuração pessoal, não ao repo.
