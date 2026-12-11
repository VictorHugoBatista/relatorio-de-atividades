import json
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from relatorio_de_atividades import config as cfg_mod
from relatorio_de_atividades.cli import datas_repetidas, guia_humanizer, intervalo, main, parse_data, prompt_humanizar
from relatorio_de_atividades.coletor import (
    coletar, coletar_sessoes, novo_dia, pastas_de_sessao, sanitizar, uma_linha,
)
from collections import defaultdict
import argparse


def ts_local(d: date, hora: int = 12) -> str:
    """Timestamp ISO em UTC que cai no dia `d` no fuso local da máquina."""
    local = datetime(d.year, d.month, d.day, hora, 0).astimezone()
    return local.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def git(cwd: Path, *args: str, nome: str = "Teste Pessoa") -> str:
    return subprocess.run(
        ["git", "-c", f"user.name={nome}", "-c", "user.email=teste@example.com", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "meu-projeto"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    (r / "a.txt").write_text("a")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "Primeiro commit da semana")
    return r


def test_sanitizar_troca_o_que_nao_e_alfanumerico():
    assert sanitizar("/home/exemplo/meu.projeto") == "-home-exemplo-meu-projeto"


def test_uma_linha_corta_e_colapsa_espacos():
    assert uma_linha("a   b\n\nc") == "a b c"
    assert uma_linha("x" * 300, 10).endswith("…")
    assert len(uma_linha("x" * 300, 10)) == 10


def test_coleta_git_traz_commit_do_autor(repo: Path):
    hoje = date.today()
    texto = coletar(repo, hoje, hoje, autor="Teste Pessoa", sem_github=True, sem_sessoes=True)
    assert "Primeiro commit da semana" in texto
    assert f"## {hoje:%d/%m}" in texto


def test_coleta_git_ignora_outro_autor(repo: Path):
    hoje = date.today()
    texto = coletar(repo, hoje, hoje, autor="Outra Pessoa", sem_github=True, sem_sessoes=True)
    assert "Primeiro commit" not in texto
    assert "sem atividade registrada" in texto


def test_pasta_fora_do_repo_nao_entra_sem_extra(tmp_path: Path):
    base = tmp_path / "projects"
    (base / "-home-exemplo-meu-projeto").mkdir(parents=True)
    (base / "-home-exemplo-outro").mkdir()
    achadas = pastas_de_sessao(Path("/home/exemplo/meu-projeto"), [], [], base)
    assert [p.name for p in achadas] == ["-home-exemplo-meu-projeto"]


def test_padrao_de_pasta_da_config_acha_workspace(tmp_path: Path):
    base = tmp_path / "projects"
    (base / "-workspaces-meu-projeto-abc").mkdir(parents=True)
    (base / "-workspaces-outro-abc").mkdir()
    achadas = pastas_de_sessao(Path("/qualquer/meu-projeto"), [], ["-workspaces-{nome}-"], base)
    assert [p.name for p in achadas] == ["-workspaces-meu-projeto-abc"]


def test_sessoes_filtram_pelo_timestamp_da_mensagem(tmp_path: Path):
    pasta = tmp_path / "sessao"
    pasta.mkdir()
    dentro = date.today()
    fora = dentro.replace(day=1) if dentro.day > 1 else dentro.replace(day=28, month=1)
    linhas = [
        {"type": "user", "timestamp": ts_local(dentro), "message": {"content": "pedido de hoje"}},
        {"type": "user", "timestamp": ts_local(fora), "message": {"content": "pedido antigo"}},
        {"type": "user", "timestamp": ts_local(dentro), "isSidechain": True, "message": {"content": "lateral"}},
        {"type": "user", "timestamp": ts_local(dentro), "message": {"content": "<command-name>x</command-name>"}},
        {"type": "assistant", "timestamp": ts_local(dentro), "message": {"content": "resposta"}},
    ]
    (pasta / "s.jsonl").write_text("\n".join(json.dumps(l) for l in linhas), encoding="utf-8")
    dias = defaultdict(novo_dia)
    coletar_sessoes([pasta], dentro, dentro, dias)
    pedidos = dias[dentro]["pedidos_ao_claude"]
    assert len(pedidos) == 1 and "pedido de hoje" in pedidos[0]


def test_parse_data_aceita_formas_curtas():
    hoje = date(2026, 12, 9)
    assert parse_data("hoje", hoje) == hoje
    assert parse_data("ontem", hoje) == date(2026, 12, 8)
    assert parse_data("anteontem", hoje) == date(2026, 12, 7)
    assert parse_data("12", hoje) == date(2026, 12, 12)
    assert parse_data("2026-11-30", hoje) == date(2026, 11, 30)


def test_intervalo_padrao_e_semana_passada_de_seg_a_dom():
    hoje = date(2026, 12, 9)  # quarta
    args = argparse.Namespace(dia=None, esta_semana=False, desde=None, ate=None)
    assert intervalo(args, hoje) == (date(2026, 11, 30), date(2026, 12, 6))


def test_linhas_longas_so_marca_frase_acima_do_limite():
    from relatorio_de_atividades.cli import linhas_longas

    curta = "**08/12:** " + " ".join(["palavra"] * 10)
    longa = "**08/12:** " + " ".join(["palavra"] * 40)
    texto = f"{curta}\n{longa}\nlinha sem data que é longa " + " ".join(["x"] * 50)
    assert linhas_longas(texto, 30) == [longa]


def test_config_ausente_vira_padrao(tmp_path: Path):
    cfg = cfg_mod.carregar(tmp_path / "nao-existe.toml")
    assert cfg.modelo == "sonnet"
    assert cfg.exemplos == []


def test_config_le_exemplos_e_padroes(tmp_path: Path):
    arq = tmp_path / "c.toml"
    arq.write_text(
        '[saida]\nmodelo = "opus"\nexemplos = ["Testes da busca"]\navisar_dia_util_vazio = true\n'
        '[sessoes]\npadroes_pasta = ["-workspaces-{nome}-"]\n',
        encoding="utf-8",
    )
    cfg = cfg_mod.carregar(arq)
    assert cfg.modelo == "opus"
    assert "Testes da busca" in cfg.prompt()
    assert "dia útil" in cfg.prompt()
    assert cfg.padroes_pasta == ["-workspaces-{nome}-"]


def test_guia_humanizer_vem_no_pacote(capsys):
    guia = guia_humanizer()
    assert "mackswendhell/humanizer-pt-br" in guia and "Humanizer PT-BR" in guia
    assert main(["--guia-humanizer"]) == 0
    assert capsys.readouterr().out == guia


def test_prompt_humanizar_leva_guia_linhas_e_limite():
    p = prompt_humanizar("**09/12:** Ajuste na busca", 30)
    assert p.startswith(guia_humanizer())
    assert p.endswith("**09/12:** Ajuste na busca")
    assert "Máximo de 30 palavras" in p
    assert "nunca verbo em primeira pessoa" in p


def test_config_humanizar(tmp_path):
    assert cfg_mod.carregar(tmp_path / "nao-existe.toml").humanizar is True
    arq = tmp_path / "c.toml"
    arq.write_text("[saida]\nhumanizar = false\n", encoding="utf-8")
    assert cfg_mod.carregar(arq).humanizar is False


def test_datas_repetidas():
    assert datas_repetidas("**11/12:** A\n\n**11/12:** B\n**12/12:** C") == ["11/12"]
    assert datas_repetidas("**11/12:** A\n**12/12:** B") == []
