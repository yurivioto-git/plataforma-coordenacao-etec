"""Relatório “Menções entregues” (rptMencoesEntregues.xlsx) do NSA: totais de MB/B/R/I por componente.

Não traz alunos nem RM, então não dá para calcular o risco individual: serve para conferir (e complementar) o que foi
lido do PDF. Os textos do campo “Diagnóstico” não são guardados (podem citar alunos)."""
import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from io import BytesIO

import openpyxl


class FormatoInvalido(Exception):
    pass


@dataclass
class LinhaResumo:
    curso: str
    turma: str
    serie: str
    componente: str
    bimestre: int
    mb: int
    b: int
    r: int
    i: int


def normalizar(txt: str) -> str:
    t = unicodedata.normalize("NFD", txt or "")
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^A-Z0-9 ]", "", t.upper()).strip()


ABREVIATURAS = {
    "LP": "LINGUA PORTUGUESA", "LI": "LINGUA INGLESA", "EF": "EDUCACAO FISICA", "MAT": "MATEMATICA",
    "BIO": "BIOLOGIA", "FIS": "FISICA", "QUI": "QUIMICA", "HIST": "HISTORIA", "GEO": "GEOGRAFIA",
    "PW I": "PROGRAMACAO WEB I", "PW II": "PROGRAMACAO WEB II", "PW III": "PROGRAMACAO WEB III",
    "PTIC": "PROJETOS DE TECNOLOGIA DE INFORMACAO E COMUNICACAO", "PA": "PROGRAMACAO E ALGORITMOS",
    "SEIT": "SISTEMAS EMBARCADOS E IOT", "CPRT": "CONDUTA PROFISSIONAL E RELACOES DE TRABALHO",
    "BD I": "BANCO DE DADOS I", "BD II": "BANCO DE DADOS II", "BD III": "BANCO DE DADOS III",
}


def canonico(nome: str) -> str:
    """Chave de comparação: “PW I” e “PROGRAMAÇÃO WEB I” viram a mesma."""
    k = normalizar(nome)
    return ABREVIATURAS.get(k, k)


def _int(v):
    try:
        return int(float(str(v).replace(",", ".")))
    except (TypeError, ValueError):
        return 0


def e_resumo(conteudo: bytes) -> bool:
    try:
        wb = openpyxl.load_workbook(BytesIO(conteudo), read_only=True, data_only=True)
        for linha in wb.active.iter_rows(max_row=20, values_only=True):
            cel = {normalizar(str(c)) for c in linha if c is not None}
            if {"CURSO", "COMPONENTE", "BIMESTRE", "MB", "I"} <= cel:
                return True
    except Exception:
        return False
    return False


def ler(conteudo: bytes) -> list[LinhaResumo]:
    try:
        wb = openpyxl.load_workbook(BytesIO(conteudo), data_only=True)
    except Exception as e:
        raise FormatoInvalido(f"não consegui abrir a planilha ({e.__class__.__name__}).")
    linhas = list(wb.active.iter_rows(values_only=True))
    cab, cols = None, {}
    for n, linha in enumerate(linhas):
        achados = {normalizar(str(c)): j for j, c in enumerate(linha) if c is not None}
        if {"CURSO", "COMPONENTE", "BIMESTRE", "MB", "B", "R", "I"} <= set(achados):
            cab, cols = n, achados
            break
    if cab is None:
        raise FormatoInvalido("não parece o relatório “Menções entregues” do NSA (rptMencoesEntregues).")
    saida, curso, turma, serie = [], "", "", ""
    for linha in linhas[cab + 1:]:
        txt = " ".join(str(c) for c in linha if c is not None)
        if "TOTAIS" in normalizar(txt):
            continue
        def cel(nome):
            v = linha[cols[nome]] if cols[nome] < len(linha) else None
            return "" if v is None else str(v).strip()
        curso = cel("CURSO") or curso
        turma = cel("TURMA") or turma if "TURMA" in cols else turma
        serie = (cel("MODULOSERIE") or serie) if "MODULOSERIE" in cols else serie
        comp = cel("COMPONENTE")
        m = re.search(r"([1-4])", cel("BIMESTRE"))
        if not comp or not m:
            continue
        saida.append(LinhaResumo(curso, turma, serie, comp, int(m.group(1)),
                                 _int(cel("MB")), _int(cel("B")), _int(cel("R")), _int(cel("I"))))
    if not saida:
        raise FormatoInvalido("o relatório não tem linhas de componentes.")
    return saida


@dataclass
class Comparacao:
    linhas: list = field(default_factory=list)  # dicts: componente, nsa{}, plataforma{}|None, ok
    sem_resumo: list = field(default_factory=list)  # componentes lidos do PDF e ausentes no relatório

    @property
    def divergentes(self):
        return [l for l in self.linhas if not l["ok"]]


def comparar(resumos, mencoes) -> Comparacao:
    """resumos: iterável com .componente/.mb/.b/.r/.i; mencoes: iterável (componente, valor) das menções da plataforma."""
    plat = {}
    nomes = {}
    for comp, valor in mencoes:
        k = canonico(comp)
        nomes.setdefault(k, comp)
        plat.setdefault(k, {"MB": 0, "B": 0, "R": 0, "I": 0})
        plat[k][valor] = plat[k].get(valor, 0) + 1
    comp = Comparacao()
    usados = set()
    for r in resumos:
        k = canonico(r.componente)
        if k not in plat:
            parecido = difflib.get_close_matches(k, [x for x in plat if x not in usados], n=1, cutoff=0.8)
            k = parecido[0] if parecido else k
        usados.add(k)
        nsa = {"MB": r.mb, "B": r.b, "R": r.r, "I": r.i}
        p = plat.get(k)
        comp.linhas.append({"componente": r.componente, "nsa": nsa, "plataforma": p,
                            "ok": p is not None and all(p.get(v, 0) == nsa[v] for v in nsa)})
    comp.sem_resumo = [nomes[k] for k in plat if k not in usados]
    return comp
