---
name: relatorio-de-atividades
description: Lista o que a pessoa fez num projeto num dia ou num intervalo de datas, uma frase simples por dia, a partir de commits, GitHub e sessões do Claude Code. Use quando pedirem "o que fiz hoje", "a frase de ontem", "o que fiz desde o dia X", relatório de atividades, timesheet, resumo da semana ou apontamento de horas de um projeto.
---

# Relatório de atividades

## 1. Coletar

Use o comando `relatorio-semana` com `--bruto`: ele só coleta, e a frase quem escreve é você, nesta sessão. Sem `--bruto` ele chama o `claude -p` e escreve sozinho, o que serve no terminal, não aqui.

```bash
relatorio-semana --bruto --dia                 # hoje
relatorio-semana --bruto --dia ontem           # ou anteontem, ou AAAA-MM-DD
relatorio-semana --bruto                       # semana passada, seg a dom
relatorio-semana --bruto --esta-semana         # de segunda até hoje
relatorio-semana --bruto --desde AAAA-MM-DD [--ate AAAA-MM-DD]
```

- O projeto é a pasta atual; outro, `--projeto <pasta>`. As worktrees do repo fora da pasta entram sozinhas.
- Pedido sem data ("a frase do dia", "o de hoje") é `--dia`. Se diz só o dia do mês ("desde o dia 12"), o mês é o atual.
- Projeto sem GitHub: `--sem-github`.

A coleta traz, por dia: commits, ações no GitHub (PR aberto ou mergeado, issue, comentário, review), o que foi pedido ao Claude nas sessões do projeto e o git local (checkout, merge, pull). Dia sem nada aparece como "sem atividade registrada".

## 2. Escrever

Uma linha por dia com atividade, no formato `**DD/MM:** frase`. Se a pessoa mostrou exemplos na conversa, copie o tamanho e o tom deles. Os exemplos e o estilo da pessoa ficam na config (`~/.config/relatorio-de-atividades/config.toml`); leia a seção `[saida]` dali antes de escrever, se ela existir.

- Fale de ações e do resultado para o cliente ou o produto, não de partes técnicas.
- Junte o dia em uma ou duas ações, sem número de issue, nome de branch ou jargão interno.
- Pergunta ao Claude que só tirou dúvida conta como "estudo de X" ou "análise de Y". Commit de registro (chore, merge, revisões) não vira item.
- Omita o dia sem atividade.
- Pedido de um dia só: responda só a linha daquele dia.
- Nada inventado: cada frase sai de um item da coleta. Se a coleta for ambígua, abra a sessão e leia a resposta antes de resumir.

## Armadilhas

- Nunca date uma sessão pelo mtime do `.jsonl`: retomar uma sessão antiga muda o mtime. O coletor já filtra pelo timestamp de cada mensagem.
- Os eventos do GitHub cobrem só uns 90 dias e 300 eventos. Para período mais antigo, valem os commits e as sessões.
- Os eventos são filtrados pelo repo do projeto, então trabalho em outro repo fica de fora, como deve.
