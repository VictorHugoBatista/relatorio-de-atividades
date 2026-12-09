"""Linha de comando: `relatorio-de-atividades` (ou `python -m relatorio_de_atividades`).

Por padrão, a coleta vai para o `claude -p`, que escreve uma frase por dia.
Com --bruto, só a coleta é impressa, e quem escreve é quem chamou.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from . import config as cfg_mod
from .coletor import coletar, rodar


def parse_data(texto: str, hoje: date) -> date:
    """Aceita hoje, ontem, anteontem, AAAA-MM-DD ou só o dia do mês (mês atual)."""
    t = texto.strip().lower()
    if t == "hoje":
        return hoje
    if t == "ontem":
        return hoje - timedelta(days=1)
    if t == "anteontem":
        return hoje - timedelta(days=2)
    if t.isdigit():
        return hoje.replace(day=int(t))
    return date.fromisoformat(texto)


def intervalo(args: argparse.Namespace, hoje: date) -> tuple[date, date]:
    seg_desta = hoje - timedelta(days=hoje.weekday())
    if args.dia is not None:
        d = parse_data(args.dia or "hoje", hoje)
        return d, d
    if args.esta_semana:
        return seg_desta, hoje
    if args.desde:
        desde = parse_data(args.desde, hoje)
        ate = parse_data(args.ate, hoje) if args.ate else hoje
        return desde, ate
    return seg_desta - timedelta(days=7), seg_desta - timedelta(days=1)  # semana passada, seg a dom


def monta_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="relatorio-de-atividades", description=(
        "Uma frase por dia do que foi feito num projeto: commits, GitHub, pedidos ao Claude e git local."))
    ap.add_argument("--projeto", default=".", help="pasta do repo (padrão: a atual)")
    grupo = ap.add_mutually_exclusive_group()
    grupo.add_argument("--dia", nargs="?", const="", metavar="DATA",
                       help="um dia só: hoje (padrão), ontem, anteontem, AAAA-MM-DD ou dia do mês")
    grupo.add_argument("--esta-semana", action="store_true", help="de segunda até hoje")
    ap.add_argument("--desde", help="início do intervalo (AAAA-MM-DD ou dia do mês)")
    ap.add_argument("--ate", help="fim do intervalo (padrão: hoje)")
    ap.add_argument("--bruto", action="store_true", help="só a coleta, sem o modelo")
    ap.add_argument("--modelo", help="modelo do claude -p (padrão: o da config, sonnet)")
    ap.add_argument("--config", type=Path, help="arquivo TOML (padrão: ~/.config/relatorio-de-atividades/config.toml)")
    ap.add_argument("--autor", help="autor do git (padrão: git config user.name)")
    ap.add_argument("--gh-user", help="login do GitHub (padrão: o do gh auth)")
    ap.add_argument("--pasta-sessao", action="append", default=[],
                    help="outro caminho cujas sessões do Claude contam (worktree fora do repo)")
    ap.add_argument("--sem-github", action="store_true")
    ap.add_argument("--sem-sessoes", action="store_true")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = monta_parser().parse_args(argv)
    cfg = cfg_mod.carregar(args.config)
    projeto = Path(os.path.expanduser(args.projeto)).resolve()

    raiz = rodar(["git", "rev-parse", "--show-toplevel"], cwd=projeto).strip()
    if not raiz:
        print(f"não é um repositório git: {projeto}", file=sys.stderr)
        return 1
    raiz_path = Path(raiz)

    # Sessões feitas em worktrees fora da pasta do repo também contam.
    extras = list(args.pasta_sessao)
    for linha in rodar(["git", "-C", raiz, "worktree", "list", "--porcelain"]).splitlines():
        if linha.startswith("worktree "):
            wt = linha[len("worktree "):]
            if wt != raiz and not wt.startswith(raiz + os.sep):
                extras.append(wt)

    desde, ate = intervalo(args, date.today())
    coleta = coletar(
        raiz_path, desde, ate, autor=args.autor, gh_user=args.gh_user,
        pastas_extra=extras, padroes_pasta=cfg.padroes_pasta,
        sem_github=args.sem_github, sem_sessoes=args.sem_sessoes,
    )
    if args.bruto:
        print(coleta, end="")
        return 0

    modelo = args.modelo or cfg.modelo
    prompt = f"{cfg.prompt()}\n\n---\n{coleta}"
    texto = chamar_claude(prompt, modelo)
    if texto is None:
        return 1

    # O modelo nem sempre respeita o limite de palavras: repete o pedido de encurtamento
    # enquanto houver linha longa, até três chamadas no total.
    for _ in range(2):
        longas = linhas_longas(texto, cfg.max_palavras)
        if not longas:
            break
        ajuste = (f"{texto}\n\nAs linhas abaixo passam de {cfg.max_palavras} palavras. Reescreva só "
                  f"essas, no máximo {cfg.max_palavras} palavras cada, mantendo a data e a ação principal. "
                  f"Responda com o texto completo, sem introdução.\n" + "\n".join(longas))
        texto = chamar_claude(ajuste, modelo) or texto
    restantes = linhas_longas(texto, cfg.max_palavras)
    if restantes:
        print(f"aviso: {len(restantes)} linha(s) ainda passam de {cfg.max_palavras} palavras", file=sys.stderr)

    print(texto, end="")
    return 0


def contar_palavras(linha: str) -> int:
    return len(linha.split())


def linhas_longas(texto: str, limite: int) -> list[str]:
    """Linhas de frase (que começam com **DD/MM:**) com mais palavras que o limite."""
    return [l for l in texto.splitlines() if l.startswith("**") and contar_palavras(l) > limite]


def chamar_claude(prompt: str, modelo: str) -> str | None:
    r = subprocess.run(["claude", "-p", "--model", modelo, "--tools", "", "--no-session-persistence"],
                       input=prompt, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr or "claude -p falhou", file=sys.stderr)
        return None
    return r.stdout


def main_console() -> None:
    sys.exit(main())
