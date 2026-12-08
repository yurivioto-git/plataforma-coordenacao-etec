"""Leitura das exportações de faltas do NSA (Gestão Escolar – CPS).

Dois formatos suportados (Excel .xlsx):

1. "Relação de Faltas": cabeçalho com Habilitação/Turma/Ano/Módulo e Período,
   uma linha por aluno com RM, NOME, AULAS, FALTAS, FREQ. %, MATRÍCULA.
2. "Relação diária de Faltas" (rptFaltasDiariasTurma): para cada aluno, uma linha
   por componente com as faltas de cada dia (célula vazia = sem aula naquele dia,
   "0" = presente, "N" = N aulas de falta) e uma linha "Total".

Este módulo não depende do Django, para poder ser testado e reaproveitado.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

import openpyxl


class FormatoInvalido(ValueError):
    pass


@dataclass
class Cabecalho:
    habilitacao: str
    turma: str
    ano: int
    serie: str
    periodo_inicio: date | None = None
    periodo_fim: date | None = None


@dataclass
class AlunoTotal:
    rm: str
    nome: str
    aulas: int
    faltas: int
    percentual: Decimal
    data_matricula: date | None = None


@dataclass
class ComponenteDiario:
    nome: str
    faltas_por_dia: dict[date, int]
    faltas: int
    aulas: int
    percentual: Decimal | None


@dataclass
class AlunoDiario:
    rm: str
    nome: str
    componentes: list[ComponenteDiario] = field(default_factory=list)

    @property
    def aulas(self):
        return sum(c.aulas for c in self.componentes)

    @property
    def faltas(self):
        return sum(c.faltas for c in self.componentes)

    def dias_ausente_seguidos(self) -> int:
        """Quantos dias letivos seguidos, contando do último dia do arquivo para trás,
        o aluno faltou a todas as aulas que teve. Dias sem aula para ele são ignorados."""
        por_dia: dict[date, list[int]] = {}
        for comp in self.componentes:
            for dia, f in comp.faltas_por_dia.items():
                por_dia.setdefault(dia, []).append(f)
        seguidos = 0
        for dia in sorted(por_dia, reverse=True):
            if all(f > 0 for f in por_dia[dia]):
                seguidos += 1
            else:
                break
        return seguidos


@dataclass
class Relatorio:
    tipo: str  # "relacao" ou "diaria"
    cabecalho: Cabecalho
    alunos: list


# ---------------------------------------------------------------- utilidades

def _texto(v) -> str:
    return "" if v is None else str(v).strip()


def _numero(v) -> Decimal | None:
    t = _texto(v).replace("%", "").replace(" ", "")
    if not t:
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return Decimal(t)
    except Exception:
        return None


def _data_br(t: str) -> date | None:
    try:
        return datetime.strptime(t, "%d/%m/%Y").date()
    except ValueError:
        return None


def _ler_cabecalho(textos: list[str]) -> Cabecalho:
    junto = "  ".join(textos)
    m = re.search(r"Habilita[çc][ãa]o:\s*(.+?)\s+(?:Turma:|TURMA\s)", junto, re.I)
    if not m:
        raise FormatoInvalido("Não encontrei a linha 'Habilitação:' no cabeçalho.")
    habilitacao = re.sub(r"\s+", " ", m.group(1)).strip()
    turma = re.search(r"(TURMA\s+[A-Z0-9]+)", junto)
    ano = re.search(r"Ano:\s*(\d{4})", junto)
    serie = re.search(r"M[óo]dulo/S[ée]rie:\s*(.+?)(?:\s{2,}|\s+Componente|\s+Per[íi]odo|$)", junto)
    periodo = re.search(r"(\d{2}/\d{2}/\d{4})\s+a\s+(\d{2}/\d{2}/\d{4})", junto)
    if not (turma and ano and serie):
        raise FormatoInvalido("Cabeçalho incompleto: faltam Turma, Ano ou Módulo/Série.")
    return Cabecalho(
        habilitacao=habilitacao,
        turma=re.sub(r"\s+", " ", turma.group(1)),
        ano=int(ano.group(1)),
        serie=serie.group(1).strip(),
        periodo_inicio=_data_br(periodo.group(1)) if periodo else None,
        periodo_fim=_data_br(periodo.group(2)) if periodo else None,
    )


def _linhas(conteudo: bytes):
    wb = openpyxl.load_workbook(BytesIO(conteudo), data_only=True, read_only=True)
    ws = wb.worksheets[0]
    return [list(r) for r in ws.iter_rows(values_only=True)]


def _achar_linha_rm(linhas) -> int:
    for i, linha in enumerate(linhas):
        if any(_texto(c).upper() == "RM" for c in linha):
            return i
    raise FormatoInvalido("Não encontrei a linha de títulos com a coluna 'RM'.")


# ---------------------------------------------------------------- leitura

def ler(conteudo: bytes) -> Relatorio:
    linhas = _linhas(conteudo)
    i_rm = _achar_linha_rm(linhas)
    textos = [_texto(c) for linha in linhas[:i_rm] for c in linha if _texto(c)]
    cab = _ler_cabecalho(textos)
    titulos = [_texto(c).upper() for c in linhas[i_rm]]
    if "COMPONENTE" in titulos:
        return Relatorio("diaria", cab, _ler_diaria(linhas, i_rm, titulos, cab))
    if "AULAS" in titulos and "FALTAS" in titulos:
        return Relatorio("relacao", cab, _ler_relacao(linhas, i_rm, titulos))
    raise FormatoInvalido("Planilha não reconhecida como exportação de faltas do NSA.")


def _ler_relacao(linhas, i_rm, titulos) -> list[AlunoTotal]:
    col = {t: titulos.index(t) for t in titulos if t}
    c_freq = next((i for t, i in col.items() if t.startswith("FREQ")), None)
    c_mat = next((i for t, i in col.items() if t.startswith("MATR")), None)
    alunos = []
    for linha in linhas[i_rm + 1:]:
        rm = _texto(linha[col["RM"]]) if col["RM"] < len(linha) else ""
        if not rm or not rm.isdigit():
            continue
        aulas = int(_numero(linha[col["AULAS"]]) or 0)
        faltas = int(_numero(linha[col["FALTAS"]]) or 0)
        perc = _numero(linha[c_freq]) if c_freq is not None else None
        if perc is None:
            perc = Decimal(100) if aulas == 0 else Decimal(100) * (aulas - faltas) / aulas
        mat = linha[c_mat] if c_mat is not None else None
        if isinstance(mat, datetime):
            mat = mat.date()
        elif isinstance(mat, str):
            mat = _data_br(mat.strip())
        alunos.append(AlunoTotal(rm, _texto(linha[col["NOME"]]), aulas, faltas, perc.quantize(Decimal("0.01")), mat))
    return alunos


def _ler_diaria(linhas, i_rm, titulos, cab: Cabecalho) -> list[AlunoDiario]:
    c_rm, c_nome, c_comp = titulos.index("RM"), titulos.index("NOME"), titulos.index("COMPONENTE")
    datas_linha = [_texto(c) for c in linhas[i_rm + 1]]
    ano = cab.periodo_inicio.year if cab.periodo_inicio else cab.ano
    colunas_data: dict[int, date] = {}
    c_faltas = c_aulas = c_freq = None
    mes_anterior = 0
    for j, t in enumerate(datas_linha):
        m = re.fullmatch(r"(\d{2})/(\d{2})", t)
        if m:
            dia, mes = int(m.group(1)), int(m.group(2))
            if mes < mes_anterior:  # virada de ano dentro do período
                ano += 1
            mes_anterior = mes
            colunas_data[j] = date(ano, mes, dia)
        elif t.upper() == "FALTAS":
            c_faltas = j
        elif t.upper() == "AULAS":
            c_aulas = j
        elif t.upper().startswith("FREQ"):
            c_freq = j
    if not colunas_data:
        raise FormatoInvalido("Não encontrei as datas (dd/mm) na Relação diária de Faltas.")

    alunos: list[AlunoDiario] = []
    atual: AlunoDiario | None = None
    for linha in linhas[i_rm + 2:]:
        rm = _texto(linha[c_rm]) if c_rm < len(linha) else ""
        comp = _texto(linha[c_comp]) if c_comp < len(linha) else ""
        if rm.isdigit():
            atual = AlunoDiario(rm, _texto(linha[c_nome]))
            alunos.append(atual)
        if not comp or atual is None:
            continue
        if comp.upper() == "TOTAL":
            atual = None
            continue
        faltas_dia = {}
        for j, d in colunas_data.items():
            if j < len(linha):
                n = _numero(linha[j])
                if n is not None:
                    faltas_dia[d] = int(n)
        faltas = _numero(linha[c_faltas]) if c_faltas is not None else None
        aulas = _numero(linha[c_aulas]) if c_aulas is not None else None
        perc = _numero(linha[c_freq]) if c_freq is not None else None
        atual.componentes.append(ComponenteDiario(
            nome=comp,
            faltas_por_dia=faltas_dia,
            faltas=int(faltas) if faltas is not None else sum(faltas_dia.values()),
            aulas=int(aulas) if aulas is not None else 0,
            percentual=perc,
        ))
    return alunos
