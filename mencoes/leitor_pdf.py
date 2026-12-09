"""Leitura do PDF "Divulgação dos Resultados Finais" do NSA.

O NSA entrega esse relatório como imagem escaneada (sem texto), então a leitura
é feita assim: acha a grade da tabela pelas linhas pretas, recorta cada célula e
lê com o Tesseract (OCR). Para ficar rápido, as células de uma coluna são
empilhadas numa imagem só, uma por linha, e lidas de uma vez.

Depende dos programas `pdftoppm` (poppler-utils) e `tesseract` no servidor.
"""
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

DPI = 200
TINTA = 175  # tom de cinza abaixo do qual o pixel conta como tinta (traços finos ficam acinzentados)
LINGUA = "por"  # pacote tesseract-ocr-por
MENCOES = {"MB", "B", "R", "I"}


class PdfIlegivel(Exception):
    pass


@dataclass
class LinhaAluno:
    rm: str
    mencoes: dict  # componente -> "MB"/"B"/"R"/"I"
    resultado: str = ""
    frequencia: float | None = None
    ilegiveis: list = field(default_factory=list)  # componentes cuja menção não foi possível ler
    pagina: int = 0
    linha: int = 0


@dataclass
class ResultadoPdf:
    curso: str = ""
    serie: int | None = None
    turma: str = ""
    ano: int | None = None
    semestre: int | None = None
    componentes: list = field(default_factory=list)
    alunos: list = field(default_factory=list)
    avisos: list = field(default_factory=list)
    depurar: list | None = None


def _grupos(indices, folga=3):
    g = []
    for i in indices:
        if g and i - g[-1][-1] <= folga:
            g[-1].append(i)
        else:
            g.append([i])
    return [int(np.mean(x)) for x in g]


def _sem_linhas(a: np.ndarray) -> np.ndarray:
    """Apaga as linhas da tabela (atrapalham o OCR do texto)."""
    a = a.copy()
    e = a < 140
    for eixo, minimo in ((1, 80), (0, 30)):
        m = e if eixo == 1 else e.T
        alvo = a if eixo == 1 else a.T
        for i in range(m.shape[0]):
            d = np.diff(np.concatenate([[0], m[i].astype(np.int8), [0]]))
            for ini, fim in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
                if fim - ini > minimo:
                    alvo[i, ini:fim] = 255
    return a


def _tesseract(img: Image.Image, psm=6, lista=None, lingua="eng") -> str:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "i.png"
        img.save(p)
        cmd = ["tesseract", str(p), "stdout", "--psm", str(psm), "-l", lingua]
        if lista:
            cmd += ["-c", f"tessedit_char_whitelist={lista}"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.stdout


def _tem_tinta(cel: np.ndarray) -> bool:
    return (cel < TINTA).sum() > 15


def _aparar(cel: Image.Image, margem=6, margem_lateral=None) -> Image.Image:
    """Tira as bordas da célula e recorta só a tinta, com respiro."""
    w, h = cel.size
    ml = margem if margem_lateral is None else margem_lateral
    cel = cel.crop((ml, margem, w - ml, h - margem))
    caixa = ImageOps.invert(cel).point(lambda v: 255 if v > 100 else 0).getbbox()
    if caixa:
        cel = cel.crop(caixa)
    return ImageOps.expand(cel, border=12, fill=255)


def _empilhar(celulas, altura_linha=None):
    """Junta recortes numa imagem só, um por linha, para um OCR de uma vez."""
    larg = max(c.size[0] for c in celulas) + 40
    alt_l = altura_linha or (max(c.size[1] for c in celulas) + 24)
    img = Image.new("L", (larg, alt_l * len(celulas)), 255)
    for i, c in enumerate(celulas):
        img.paste(c, (20, i * alt_l + (alt_l - c.size[1]) // 2))
    return img


def _ler_coluna(celulas, lista, psm=6):
    linhas = [x.strip().replace(" ", "") for x in _tesseract(_empilhar(celulas), psm, lista).splitlines()]
    return [x for x in linhas if x]


def _ler_um(cel, lista, psm=7, juntar=True):
    t = _tesseract(cel, psm, lista).strip()
    return t.replace(" ", "") if juntar else t


def _ampliar(c, f=2):
    return c.resize((c.size[0] * f, c.size[1] * f), Image.LANCZOS)


def classificar_mencao(cel: Image.Image):
    """Diz se a célula tem MB, B, R ou I pela forma das letras (mais confiável que OCR
    para letras soltas). Devolve None se não parecer nenhuma delas."""
    tinta = np.array(cel) < TINTA
    linhas = np.where(tinta.any(1))[0]
    cols = np.where(tinta.any(0))[0]
    if len(linhas) < 5 or len(cols) < 1:
        return None
    g = tinta[linhas[0]:linhas[-1] + 1, cols[0]:cols[-1] + 1]
    h, w = g.shape
    # Letras separadas por colunas vazias.
    vazias = ~g.any(0)
    letras, ini = [], None
    for x in range(w + 1):
        cheia = x < w and not vazias[x]
        if cheia and ini is None:
            ini = x
        elif not cheia and ini is not None:
            letras.append(g[:, ini:x])
            ini = None
    letras = [l for l in letras if l.sum() >= h * 0.5]  # descarta sujeira; um "I" fino tem 1 px de largura
    if len(letras) == 2:
        return "MB"
    if len(letras) != 1:
        return None
    l = letras[0]
    lw = l.shape[1]
    if lw < h * 0.35:
        return "I"
    # B tem barra embaixo (base cheia no meio); R tem a perna em diagonal (meio vazio).
    base = l[int(h * 0.88):, int(lw * 0.3):int(lw * 0.7)]
    return "B" if base.any(1).sum() >= 1 and base.mean() > 0.25 else "R"


def _normalizar_mencao(t):
    t = t.upper().replace("1", "I").replace("L", "I").replace("|", "I").replace("8", "B").replace("W", "M")
    return t if t in MENCOES else None


def _paginas(conteudo: bytes, pasta: Path):
    pdf = pasta / "r.pdf"
    pdf.write_bytes(conteudo)
    r = subprocess.run(["pdftoppm", "-r", str(DPI), "-png", str(pdf), str(pasta / "p")],
                       capture_output=True, timeout=300)
    if r.returncode != 0:
        raise PdfIlegivel("Não consegui abrir o PDF.")
    return sorted(pasta.glob("p-*.png"))


def _cabecalho(img: Image.Image, topo: int, res: ResultadoPdf):
    texto = _tesseract(Image.fromarray(_sem_linhas(np.array(img)[:topo])), lingua=LINGUA)
    t = texto.upper()
    m = re.search(r"CURSO\s*:\s*(.+?)\s*(?:M[OÓ]DULO|$)", t, re.M)
    if m:
        curso = m.group(1).strip()
        mt = re.search(r"\s*-\s*TURMA\s+([A-Z])$", curso)
        if mt:
            res.turma = mt.group(1)
            curso = curso[:mt.start()]
        res.curso = curso
    m = re.search(r"(?<!\d)([1-4])\s*[ªAº°O2]?\s*S[EÉ]RIE(?:\s*-\s*([A-Z])\b)?", t)  # "1ª" às vezes sai "12"
    if m:
        res.serie = int(m.group(1))
        res.turma = res.turma or (m.group(2) or "")
    m = re.search(r"SEMESTRE\s*/\s*(20\d\d)", t)
    if m:
        res.ano = int(m.group(1))
    m = re.search(r"([12])\s*[ºª°O]?\s*SEMESTRE", t)
    if m:
        res.semestre = int(m.group(1))


def ler(conteudo: bytes) -> ResultadoPdf:
    res = ResultadoPdf()
    with tempfile.TemporaryDirectory() as d:
        paginas = _paginas(conteudo, Path(d))
        if not paginas:
            raise PdfIlegivel("O PDF não tem páginas.")
        for n, arq in enumerate(paginas, 1):
            _ler_pagina(Image.open(arq).convert("L"), n, res)
    if not res.alunos:
        raise PdfIlegivel("Não encontrei a tabela de alunos. É o PDF “Divulgação dos Resultados Finais” do NSA?")
    return res


def _ler_pagina(img: Image.Image, n: int, res: ResultadoPdf):
    a = np.array(img)
    escuro = a < 140
    H, W = escuro.shape
    hl = _grupos(np.where(escuro.sum(1) / W > 0.5)[0])
    if len(hl) < 3:
        res.avisos.append(f"Página {n}: tabela não encontrada.")
        return
    vaos = np.diff(hl)
    i_cab = int(np.argmax(vaos))  # linha do cabeçalho (nomes dos componentes, em pé) é a mais alta
    topo_cab, base_cab = hl[i_cab], hl[i_cab + 1]
    passo = float(np.median(vaos[i_cab + 1:])) if len(vaos) > i_cab + 1 else 0
    linhas = [(hl[k], hl[k + 1]) for k in range(i_cab + 1, len(hl) - 1) if abs(vaos[k] - passo) < passo * 0.4]
    faixa = escuro[topo_cab:hl[-1]]
    vl = _grupos(np.where(faixa.sum(0) / max(1, hl[-1] - topo_cab) > 0.7)[0])
    if len(vl) < 8 or not linhas:
        res.avisos.append(f"Página {n}: grade da tabela não reconhecida.")
        return
    colunas = list(zip(vl[:-1], vl[1:]))
    if not res.curso:
        _cabecalho(img, topo_cab, res)

    # Cabeçalho: RM | Aulas | Faltas | Freq % | componentes... | (vazias) | Resultado final
    comps = []
    for j, (x0, x1) in enumerate(colunas[4:-1], start=4):
        cel = a[topo_cab + 4:base_cab - 4, x0 + 4:x1 - 4]
        if not _tem_tinta(cel):
            continue
        rot = _aparar(img.crop((x0, topo_cab, x1, base_cab))).rotate(-90, expand=True)
        comps.append((j, rot))
    nomes = [_nome_cabecalho(c) for _, c in comps]
    nomes = [_nome_componente(x) for x in nomes]
    if not res.componentes:
        res.componentes = nomes
    elif nomes != res.componentes:
        res.avisos.append(f"Página {n}: componentes diferentes da página 1; usei os da página 1.")
        nomes = res.componentes[:len(nomes)]

    def recorte(k, j):
        (y0, y1), (x0, x1) = linhas[k], colunas[j]
        return img.crop((x0, y0, x1, y1))

    # RM (sempre preenchido) – uma leitura para a coluna inteira.
    rm_cels = [_aparar(recorte(k, 0)) for k in range(len(linhas))]
    # Cada RM é lido sozinho e ampliado (a leitura da coluna inteira confundia 9 com 0 em alguns casos).
    rms = [_ler_um(_ampliar(c), "0123456789", psm=7) for c in rm_cels]
    resultado_cels = [_aparar(recorte(k, len(colunas) - 1)) for k in range(len(linhas))]
    resultados = _ler_coluna(resultado_cels, "ABCDEFGHIJKLMNOPQRSTUVWXYZ ", psm=6)
    if len(resultados) != len(linhas):
        resultados = [_ler_um(c, "ABCDEFGHIJKLMNOPQRSTUVWXYZ ") for c in resultado_cels]

    # Menções: todas as células com tinta, empilhadas.
    posicoes, cels = [], []
    for k in range(len(linhas)):
        for (j, _), nome in zip(comps, nomes):
            c = recorte(k, j)
            if _tem_tinta(np.array(c)[4:-4, 4:-4]):
                posicoes.append((k, nome))
                cels.append(_aparar(c, margem=5, margem_lateral=10))
    lidas = [classificar_mencao(c) or "" for c in cels]
    if res.depurar is not None:
        res.depurar += [(n, k, nome, c, m) for (k, nome), c, m in zip(posicoes, cels, lidas)]
    por_linha, ilegiveis = {}, {}
    for (k, nome), txt in zip(posicoes, lidas):
        m = _normalizar_mencao(txt)
        if m is None:
            ilegiveis.setdefault(k, []).append(nome)
            continue
        por_linha.setdefault(k, {})[nome] = m

    freqs = [None] * len(linhas)
    for k in range(len(linhas)):
        rm = re.sub(r"\D", "", rms[k] if k < len(rms) else "")
        res.alunos.append(LinhaAluno(rm=rm, mencoes=por_linha.get(k, {}),
                                     resultado=resultados[k] if k < len(resultados) else "",
                                     frequencia=freqs[k], ilegiveis=ilegiveis.get(k, []),
                                     pagina=n, linha=k + 1))


def _nome_cabecalho(c: Image.Image) -> str:
    t = _tesseract(_ampliar(c), 7, "ABCDEFGHIJKLMNOPQRSTUVWXYZÁÉÍÓÚÂÊÔÃÕÇ0123456789 ", lingua=LINGUA).strip()
    # O OCR costuma perder numerais romanos soltos ("PW I"): conta as barras no fim da imagem.
    barras = _barras_finais(c)
    if barras:
        base = re.sub(r"\s*[I1|]{%d}$" % barras, "", t) if not re.search(r"\sI{%d}$" % barras, t) else t[:-barras]
        t = f"{base.strip()} {'I' * barras}"
    return _nome_componente(t)


def _barras_finais(c: Image.Image) -> int:
    """Quantas letras "I" isoladas há no fim do texto (depois de um espaço)."""
    tinta = np.array(c) < 140
    linhas = np.where(tinta.any(1))[0]
    if len(linhas) < 5:
        return 0
    h = linhas[-1] - linhas[0] + 1
    cols = tinta.any(0)
    blocos, ini = [], None
    for x in range(len(cols) + 1):
        v = x < len(cols) and cols[x]
        if v and ini is None:
            ini = x
        elif not v and ini is not None:
            blocos.append((ini, x))
            ini = None
    n = 0
    for k in range(len(blocos) - 1, 0, -1):
        ini, fim = blocos[k]
        if fim - ini >= h * 0.35:
            return 0
        n += 1
        if ini - blocos[k - 1][1] > h * 0.3:  # espaço entre palavras: acabou o numeral
            return n if n <= 3 else 0
    return 0


# Nomes que não cabem na célula do cabeçalho e saem cortados no PDF.
NOMES_CORTADOS = {"PROGRAMAÇÃO W": "PROGRAMAÇÃO WEB", "PROGRAMAÇÃO WE": "PROGRAMAÇÃO WEB"}


def _nome_componente(t):
    t = re.sub(r"\s+", " ", t.strip().upper())
    t = NOMES_CORTADOS.get(t, t)
    t = re.sub(r"^PW ?[1lI|]$", "PW I", t)
    t = re.sub(r"^BD ?[1lI|]$", "BD I", t)
    return t
