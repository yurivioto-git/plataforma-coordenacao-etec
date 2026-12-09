"""Lê a “Lista de Menções” (xlsx) exportada pelo NSA: uma linha por aluno, uma coluna por componente.

Substitui o OCR do PDF: os valores vêm exatos. Os nomes dos alunos NÃO são lidos nem guardados (só o RM)."""
import re
from io import BytesIO

import openpyxl

from .leitor_pdf import LinhaAluno, PdfIlegivel, ResultadoPdf

VALORES = {"MB", "B", "R", "I"}


def _abrir(conteudo):
    try:
        return openpyxl.load_workbook(BytesIO(conteudo), read_only=True, data_only=True).active
    except Exception:
        return None


def e_lista(conteudo: bytes) -> bool:
    ws = _abrir(conteudo)
    if ws is None:
        return False
    try:
        for n, linha in enumerate(ws.iter_rows(max_row=8, values_only=True)):
            txt = " ".join(str(c) for c in linha if c is not None)
            if n == 0 and "LISTA DE MEN" not in txt.upper():
                return False
            cel = [str(c).strip().upper() for c in linha if c is not None]
            if "RM" in cel and "NOME" in cel:
                return True
    except Exception:
        return False
    return False


def ler(conteudo: bytes):
    """Devolve (ResultadoPdf, bimestre)."""
    ws = _abrir(conteudo)
    if ws is None:
        raise PdfIlegivel("não consegui abrir a planilha.")
    linhas = list(ws.iter_rows(values_only=True))
    cabecalho = " ".join(str(c) for linha in linhas[:4] for c in linha if c is not None)
    m_curso = re.search(r"Habilita[çc][ãa]o:\s*(.+?)\s+Turma:", cabecalho)
    m_turma = re.search(r"Turma:\s*(.+?)\s+(?:Semestre|Ano):", cabecalho)
    m_ano = re.search(r"Ano:\s*(\d{4})", cabecalho)
    m_serie = re.search(r"M[óo]dulo/S[ée]rie:\s*([1-4])", cabecalho)
    m_bim = re.search(r"Bimestre/Trimestre:\s*([1-4])", cabecalho)
    if not (m_curso and m_bim):
        raise PdfIlegivel("o cabeçalho da lista não tem curso ou bimestre.")
    ini = next((n for n, l in enumerate(linhas)
                if l and "RM" in [str(c).strip().upper() for c in l if c is not None]), None)
    if ini is None:
        raise PdfIlegivel("não achei a linha de títulos (RM, NOME, …).")
    titulos = [("" if c is None else str(c).strip()) for c in linhas[ini]]
    cols = [(j, t) for j, t in enumerate(titulos) if j >= 4 and t and t.upper() not in ("GRUPO", "FREQ %", "FREQ")]
    j_rm = titulos.index("RM")
    j_freq = next((j for j, t in enumerate(titulos) if t.upper().startswith("FREQ")), None)
    r = ResultadoPdf(curso=m_curso.group(1).strip(), turma=(m_turma.group(1).strip() if m_turma else ""),
                     serie=int(m_serie.group(1)) if m_serie else None, semestre=None,
                     componentes=[t for _, t in cols])
    # “Ano” do NSA é o ano de ingresso; o ano letivo é ingresso + série - 1.
    if m_ano:
        r.ano = int(m_ano.group(1)) + ((r.serie or 1) - 1)
    for n, linha in enumerate(linhas[ini + 1:], 1):
        rm = re.sub(r"\D", "", str(linha[j_rm])) if j_rm < len(linha) and linha[j_rm] is not None else ""
        if not rm:
            continue
        mencoes, ilegiveis = {}, []
        for j, comp in cols:
            v = str(linha[j]).strip().upper() if j < len(linha) and linha[j] is not None else ""
            if v in VALORES:
                mencoes[comp] = v
            elif v:
                ilegiveis.append(comp)
        freq = linha[j_freq] if j_freq is not None and j_freq < len(linha) else None
        r.alunos.append(LinhaAluno(rm=rm, mencoes=mencoes, ilegiveis=ilegiveis, pagina=1, linha=n,
                                   frequencia=float(freq) if isinstance(freq, (int, float)) else None))
    if not r.alunos:
        raise PdfIlegivel("a lista não tem alunos.")
    return r, int(m_bim.group(1))
