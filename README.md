# relatorio-de-atividades

Lista, dia a dia, o que uma pessoa fez num repositório: commits, PRs, issues, comentários, reviews, pedidos ao Claude Code e movimentos do git local. Pode também pedir ao `claude -p` uma frase por dia, pronta para uma planilha de horas.

## Uso

```bash
python3 -m relatorio_de_atividades --bruto                  # semana passada, seg a dom
python3 -m relatorio_de_atividades --bruto --dia ontem      # um dia
python3 -m relatorio_de_atividades --bruto --desde 2026-11-30 --ate 2026-12-06
python3 -m relatorio_de_atividades --projeto ~/repo --sem-github
```

Sem `--bruto`, a coleta vai para `claude -p` e sai o texto final. Antes de imprimir, o texto passa pelo guia [humanizer-pt-br](https://github.com/mackswendhell/humanizer-pt-br) (cópia MIT em `src/relatorio_de_atividades/humanizer_pt_br.md`), que tira os traços de texto gerado por IA; `--sem-humanizar` desliga, e `--guia-humanizer` imprime o guia para quem escreve com `--bruto`. Dependências externas: `git`, e opcionalmente `gh` (GitHub) e `claude` (escrita).

## Configuração

O arquivo é opcional e fica fora do repositório, em `~/.config/relatorio-de-atividades/config.toml` (ou `--config`). Modelo de exemplo em `config.example.toml`.

- `[saida]`: modelo, instruções completas, exemplos de frase, aviso de dia útil vazio, revisão pelo humanizer (`humanizar`).
- `[sessoes]`: padrões extras de pasta em `~/.claude/projects`, com `{nome}` no lugar do nome do repo.

## Desenvolvimento

```bash
PYTHONPATH=src python3 -m pytest
```

Os testes criam um repositório git temporário e pastas de sessão falsas; não leem dados reais.

## Privacidade

O código não traz nomes de cliente nem de pessoas. Exemplos de frase e tom de escrita pertencem à config de cada um. Saídas reais da coleta (commits, títulos de PR, pedidos ao Claude) não devem ir para o repositório.
