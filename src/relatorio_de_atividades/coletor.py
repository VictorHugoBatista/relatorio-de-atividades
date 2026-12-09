"""Coleta o que a pessoa fez num projeto num intervalo de datas, agrupado por dia.

Fontes: commits do git (autor), reflog local, GitHub (PRs, issues, comentários e
eventos do usuário no repo do projeto) e as sessões do Claude Code daquele projeto.
As sessões são filtradas pelo timestamp de cada mensagem, nunca pela data de
modificação do arquivo: uma sessão antiga retomada muda o mtime sem ser do dia.
"""
from __future__ import annotations

import json
import re
import subprocess
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RUIDO_SESSAO = (
    "<", "Name this chat", "Write a short", "Base directory for this skill",
    "Another Claude session sent", "[Subagent hand-back]", "[Request interrupted",
    "Caveat:", "This session is being continued",
)


def novo_dia() -> dict:
    return {"commits": [], "git_local": [], "github": [], "push": set(), "pedidos_ao_claude": []}


def rodar(cmd: list[str], cwd: Path | None = None) -> str:
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def _utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def dia_local(ts: str) -> date:
    """ISO em UTC (com Z ou offset) para a data no fuso local da máquina."""
    return _utc(ts).astimezone().date()


def hora_local(ts: str) -> str:
    return _utc(ts).astimezone().strftime("%H:%M")


def uma_linha(texto: str, n: int = 220) -> str:
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def sanitizar(nome: str) -> str:
    """Nome de pasta como o Claude Code o grava em ~/.claude/projects."""
    return re.sub(r"[^A-Za-z0-9]", "-", nome)


# --- git ---------------------------------------------------------------------

def coletar_git(projeto: Path, autor: str, desde: date, ate: date, dias) -> None:
    fim = (ate + timedelta(days=1)).isoformat()
    log = rodar(
        ["git", "log", "--all", "--no-merges", f"--author={autor}",
         f"--since={desde.isoformat()} 00:00", f"--until={fim} 00:00",
         "--date=iso-strict", "--pretty=%ad\t%s"],
        cwd=projeto,
    )
    vistos = set()
    for linha in log.splitlines():
        ts, _, assunto = linha.partition("\t")
        if assunto in vistos:  # o mesmo commit em várias branches (cherry-pick, rebase)
            continue
        vistos.add(assunto)
        dias[dia_local(ts)]["commits"].append(f"{hora_local(ts)} {assunto}")

    reflog = rodar(["git", "reflog", "--date=iso-strict", "--pretty=%gd\t%gs"], cwd=projeto)
    for linha in reflog.splitlines():
        m = re.match(r"HEAD@\{(.+?)\}\t(.*)", linha)
        if not m:
            continue
        ts, acao = m.groups()
        d = dia_local(ts)
        if not (desde <= d <= ate) or acao.startswith("commit"):
            continue
        if re.match(r"checkout: moving from (\S+) to \1$", acao):
            continue
        dias[d]["git_local"].append(f"{hora_local(ts)} {acao}")


# --- GitHub ------------------------------------------------------------------

def repo_do_projeto(projeto: Path) -> str | None:
    url = rodar(["git", "remote", "get-url", "origin"], cwd=projeto).strip()
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
    return m.group(1) if m else None


def gh_json(args: list[str]):
    saida = rodar(["gh", *args])
    if not saida.strip():
        return []
    try:
        return json.loads(saida)
    except json.JSONDecodeError:
        # --paginate devolve um array JSON por página, colados
        return [x for parte in re.split(r"(?<=\])\s*(?=\[)", saida.strip()) for x in json.loads(parte)]


def coletar_github(repo: str, user: str, desde: date, ate: date, dias) -> None:
    faixa = f"{desde.isoformat()}..{ate.isoformat()}"
    campos = "number,title,state,createdAt,mergedAt,closedAt,url"
    for qual, rotulo in (("pr", "PR"), ("issue", "issue")):
        itens = gh_json([qual, "list", "-R", repo, "--author", user, "--state", "all",
                         "--search", f"created:{faixa}", "--limit", "200", "--json",
                         campos.replace(",mergedAt", "") if qual == "issue" else campos])
        for it in itens:
            dias[dia_local(it["createdAt"])]["github"].append(
                f"{hora_local(it['createdAt'])} abriu {rotulo} #{it['number']} ({it['state'].lower()}): {it['title']}")
    for it in gh_json(["pr", "list", "-R", repo, "--author", user, "--state", "merged",
                       "--search", f"merged:{faixa}", "--limit", "200", "--json", campos]):
        dias[dia_local(it["mergedAt"])]["github"].append(
            f"{hora_local(it['mergedAt'])} PR #{it['number']} mergeado: {it['title']}")

    # Eventos do usuário (a API guarda ~90 dias / 300 eventos): comentários, labels, reviews, merges de PR alheio
    eventos = gh_json(["api", f"users/{user}/events?per_page=100", "--paginate"])
    for ev in eventos:
        if ev.get("repo", {}).get("name", "").lower() != repo.lower():
            continue
        d = dia_local(ev["created_at"])
        if not (desde <= d <= ate):
            continue
        p, tipo = ev.get("payload", {}), ev["type"]
        alvo = p.get("issue") or p.get("pull_request") or {}
        num = f"#{alvo['number']}" if alvo.get("number") else ""
        titulo = alvo.get("title", "")
        h = hora_local(ev["created_at"])
        if tipo == "IssueCommentEvent":
            corpo = uma_linha(p.get("comment", {}).get("body", ""), 260)
            dias[d]["github"].append(f"{h} comentou em {num} ({titulo}): {corpo}")
        elif tipo == "PullRequestReviewEvent":
            dias[d]["github"].append(f"{h} revisou PR {num} ({titulo})")
        elif tipo == "PullRequestEvent" and p.get("action") == "closed" and alvo.get("merged"):
            dias[d]["github"].append(f"{h} mergeou PR {num} ({titulo})")
        elif tipo == "IssuesEvent" and p.get("action") in ("closed", "reopened", "assigned"):
            dias[d]["github"].append(f"{h} {p['action']} {num} ({titulo})")
        elif tipo == "PushEvent":
            dias[d]["push"].add(p.get("ref", "").removeprefix("refs/heads/"))


# --- sessões do Claude Code --------------------------------------------------

def pastas_de_sessao(projeto: Path, extras: list[str], padroes_pasta: list[str],
                     base: Path | None = None) -> list[Path]:
    """Pastas de ~/.claude/projects que pertencem ao projeto.

    `extras` são caminhos (worktrees fora do repo). `padroes_pasta` são nomes
    extras com {nome}, por exemplo "-workspaces-{nome}-" para um gerenciador
    de workspaces que grava as sessões com o nome do repo no meio.
    """
    base = base or Path.home() / ".claude" / "projects"
    if not base.is_dir():
        return []
    nome = sanitizar(projeto.name)
    padroes = [sanitizar(str(projeto)), *(sanitizar(str(e)) for e in extras)]
    padroes_extra = [p.replace("{nome}", nome) for p in padroes_pasta]
    achadas = []
    for p in base.iterdir():
        if not p.is_dir():
            continue
        if any(p.name == x or p.name.startswith(x + "-") for x in padroes) \
                or any(x in p.name for x in padroes_extra):
            achadas.append(p)
    return achadas


def texto_da_mensagem(conteudo) -> str:
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list):
        return " ".join(b.get("text", "") for b in conteudo if isinstance(b, dict) and b.get("type") == "text")
    return ""


def coletar_sessoes(pastas: list[Path], desde: date, ate: date, dias) -> None:
    for pasta in pastas:
        for arq in pasta.glob("*.jsonl"):
            if date.fromtimestamp(arq.stat().st_mtime) < desde:
                continue  # não foi tocada no período; o filtro de verdade é por mensagem
            with arq.open(encoding="utf-8", errors="replace") as f:
                for linha in f:
                    try:
                        reg = json.loads(linha)
                    except json.JSONDecodeError:
                        continue
                    if reg.get("type") != "user" or reg.get("isSidechain") or reg.get("isMeta"):
                        continue
                    ts = reg.get("timestamp")
                    if not ts:
                        continue
                    d = dia_local(ts)
                    if not (desde <= d <= ate):
                        continue
                    texto = texto_da_mensagem(reg.get("message", {}).get("content")).strip()
                    if not texto or texto.startswith(RUIDO_SESSAO):
                        continue
                    texto = re.sub(r"<[a-z_-]+>.*?</[a-z_-]+>", " ", texto, flags=re.S)
                    if texto.strip():
                        dias[d]["pedidos_ao_claude"].append(f"{hora_local(ts)} {uma_linha(texto)}")


# --- saída -------------------------------------------------------------------

DIA_SEMANA = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def renderizar(projeto_nome: str, autor: str, desde: date, ate: date, dias, avisos: list[str]) -> str:
    linhas = [f"# Atividade em {projeto_nome} de {desde:%d/%m} a {ate:%d/%m} (autor git: {autor})", ""]
    linhas += [f"> {aviso}" for aviso in avisos]
    d = desde
    while d <= ate:
        info = dias.get(d)
        cab = f"## {d:%d/%m} ({DIA_SEMANA[d.weekday()]})"
        if not info or not any(info.values()):
            linhas += [cab, "sem atividade registrada", ""]
        else:
            linhas.append(cab)
            for chave, titulo in (("commits", "Commits"), ("github", "GitHub"),
                                  ("pedidos_ao_claude", "Pedidos ao Claude"), ("git_local", "Git local")):
                if info[chave]:
                    linhas.append(f"### {titulo}")
                    linhas += [f"- {item}" for item in sorted(info[chave])]
            if info["push"]:
                linhas.append(f"### Branches com push\n- {', '.join(sorted(info['push']))}")
            linhas.append("")
        d += timedelta(days=1)
    return "\n".join(linhas) + "\n"


def coletar(projeto: Path, desde: date, ate: date, *, autor: str | None = None,
            gh_user: str | None = None, pastas_extra: list[str] | None = None,
            padroes_pasta: list[str] | None = None, sem_github: bool = False,
            sem_sessoes: bool = False, base_sessoes: Path | None = None) -> str:
    """Devolve a coleta em Markdown, pronta para o modelo ou para a leitura direta."""
    autor = autor or rodar(["git", "config", "user.name"], cwd=projeto).strip()
    dias: dict = defaultdict(novo_dia)
    avisos: list[str] = []

    if rodar(["git", "rev-parse", "--git-dir"], cwd=projeto):
        coletar_git(projeto, autor, desde, ate, dias)
    else:
        avisos.append(f"{projeto} não é repositório git: commits e reflog ficaram de fora")

    if not sem_github:
        repo = repo_do_projeto(projeto)
        user = gh_user or rodar(["gh", "api", "user", "--jq", ".login"]).strip()
        if repo and user:
            coletar_github(repo, user, desde, ate, dias)
        else:
            avisos.append("GitHub ficou de fora (sem remote do GitHub ou gh sem login)")

    if not sem_sessoes:
        pastas = pastas_de_sessao(projeto, pastas_extra or [], padroes_pasta or [], base_sessoes)
        coletar_sessoes(pastas, desde, ate, dias)
        if not pastas:
            avisos.append("nenhuma pasta de sessão do Claude Code achada para o projeto")

    return renderizar(projeto.name, autor, desde, ate, dias, avisos)
