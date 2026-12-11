"""Configuração pessoal: estilo do texto, exemplos e padrões de pasta de sessão.

O arquivo fica fora do repositório, em ~/.config/relatorio-de-atividades/config.toml
(ou no caminho dado por --config). Sem ele, valem os padrões deste módulo.

Exemplo de arquivo:

    [saida]
    modelo = "sonnet"
    avisar_dia_util_vazio = false
    humanizar = true                                # revisão pelo humanizer-pt-br
    instrucoes = "Escreva uma frase por dia ..."   # substitui o texto padrão
    exemplos = ["Testes da tela de login", "Ajuste no formulário de cadastro"]

    [sessoes]
    # Nomes extras de pasta em ~/.claude/projects. {nome} vira o nome do repo.
    padroes_pasta = ["-workspaces-{nome}-"]
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CAMINHO_PADRAO = (
    Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    / "relatorio-de-atividades" / "config.toml"
)

INSTRUCOES_PADRAO = """Abaixo está a coleta do que uma pessoa fez num projeto, dia a dia (commits, GitHub, pedidos ao Claude e git local). Escreva uma frase por dia com atividade, em português do Brasil, no formato `**DD/MM:** frase`.

Regras:
- Fale de ações e do resultado, não das partes técnicas. Técnico só se for necessário para entender.
- Sem número de issue, nome de branch, nome de função ou sigla interna.
- Junte o dia em uma ou duas ações. Pergunta ao Claude que só tirou dúvida vira "estudo de X" ou "análise de Y". Commit de registro (merge, revisões, chore) não vira item.
- Nada inventado: cada frase sai de um item da coleta.
- Máximo de 30 palavras por linha, sem exceção: se a frase passar, corte o detalhe menos importante e fique com uma ação só.
- Dias em ordem cronológica, do mais antigo para o mais recente.
- Omita dia sem atividade.
- Responda só com as linhas, sem introdução."""

REGRA_DIA_UTIL = (
    "- Se um dia útil (seg a sex) ficou sem nada, diga numa linha no fim; "
    "fim de semana vazio não se comenta."
)


@dataclass
class Config:
    modelo: str = "sonnet"
    instrucoes: str = INSTRUCOES_PADRAO
    exemplos: list[str] = field(default_factory=list)
    avisar_dia_util_vazio: bool = False
    humanizar: bool = True
    max_palavras: int = 30
    padroes_pasta: list[str] = field(default_factory=list)

    def prompt(self) -> str:
        """Texto de instrução que vai antes da coleta para o modelo."""
        partes = [self.instrucoes]
        if self.avisar_dia_util_vazio:
            partes.insert(1, REGRA_DIA_UTIL)
        if self.exemplos:
            partes.append("Exemplos do tamanho e do tom:\n" + "\n".join(self.exemplos))
        return "\n\n".join(partes)


def carregar(caminho: Path | None = None) -> Config:
    """Lê o TOML; arquivo ausente vira a configuração padrão."""
    caminho = caminho or CAMINHO_PADRAO
    if not caminho.is_file():
        return Config()
    dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    saida = dados.get("saida", {})
    sessoes = dados.get("sessoes", {})
    cfg = Config()
    cfg.modelo = saida.get("modelo", cfg.modelo)
    cfg.instrucoes = saida.get("instrucoes", cfg.instrucoes)
    cfg.exemplos = list(saida.get("exemplos", cfg.exemplos))
    cfg.avisar_dia_util_vazio = bool(saida.get("avisar_dia_util_vazio", cfg.avisar_dia_util_vazio))
    cfg.humanizar = bool(saida.get("humanizar", cfg.humanizar))
    cfg.max_palavras = int(saida.get("max_palavras", cfg.max_palavras))
    cfg.padroes_pasta = list(sessoes.get("padroes_pasta", cfg.padroes_pasta))
    return cfg
