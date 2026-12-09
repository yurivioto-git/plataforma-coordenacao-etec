"""Dados do relatório de acompanhamento de menções de uma turma (Excel, PDF e tela usam o mesmo conteúdo)."""
from dataclasses import dataclass, field

from escola.models import Aluno

from .models import LIMITE_REPROVACAO, Mencao

VALORES = ["I", "R", "B", "MB"]  # mesma ordem das linhas "Total de … por Disciplina" da planilha manual
COR_VALOR = {"I": "#d62828", "R": "#f4a259", "B": "#2a6fbb", "MB": "#8ecae6"}
COR_FUNDO = {"I": "F8D7DA", "R": "FFF3CD", "B": "D1E7DD", "MB": "A3CFBB"}


def situacao(qtd_i, bimestre):
    if not qtd_i:
        return "Sem I"
    if bimestre == 4:
        return "Retenção" if qtd_i >= LIMITE_REPROVACAO else "Progressão Parcial"
    return "Risco de reprovação" if qtd_i >= LIMITE_REPROVACAO else "Risco de PP"


def nivel(qtd_i):
    return "reprovacao" if qtd_i >= LIMITE_REPROVACAO else "pp" if qtd_i else "ok"


@dataclass
class Bimestre:
    numero: int
    componentes: list
    linhas: list
    contagem: dict          # valor -> [quantidade por componente]
    kpis: dict
    distribuicao: dict      # rótulo -> alunos
    transferidos: list
    em_acompanhamento: list  # RMs (ou nomes) de quem tem 1+ I

    @property
    def total_i_por_componente(self):
        return self.contagem["I"]


@dataclass
class Relatorio:
    turma: object
    ano: int
    com_nomes: bool
    bimestres: list = field(default_factory=list)

    @property
    def titulo(self):
        return f"{self.turma.curso.nome} · {self.turma.rotulo} · {self.ano}"

    def bimestre(self, numero=None):
        if not self.bimestres:
            return None
        if numero is None:
            return self.bimestres[-1]
        return next((b for b in self.bimestres if b.numero == numero), self.bimestres[-1])

    @property
    def evolucao(self):
        return [{"bimestre": b.numero, **b.kpis} for b in self.bimestres]

    @property
    def evolucao_por_componente(self):
        """Total de I por componente em cada bimestre (para ver o que melhorou ou piorou)."""
        comps = []
        for b in self.bimestres:
            for c in b.componentes:
                if c not in comps:
                    comps.append(c)
        series = []
        for b in self.bimestres:
            por = dict(zip(b.componentes, b.contagem["I"]))
            series.append({"bimestre": b.numero, "valores": [por.get(c) for c in comps]})
        return {"componentes": comps, "series": series}


def montar(turma, com_nomes=False):
    ms = list(Mencao.objects.filter(aluno__turma=turma).select_related("aluno", "aluno__frequencia"))
    ano = max((m.ano_letivo for m in ms), default=turma.ano_letivo)
    ms = [m for m in ms if m.ano_letivo == ano]
    rel = Relatorio(turma=turma, ano=ano, com_nomes=com_nomes)
    transferidos = list(turma.alunos.exclude(situacao=Aluno.Situacao.ATIVO).order_by("rm"))
    ativos = turma.alunos.filter(situacao=Aluno.Situacao.ATIVO).count()
    for b in sorted({m.bimestre for m in ms}):
        do_bim = [m for m in ms if m.bimestre == b]
        comps = []
        for m in sorted(do_bim, key=lambda m: m.ordem):
            if m.componente not in comps:
                comps.append(m.componente)
        alunos = sorted({m.aluno for m in do_bim}, key=lambda a: (a.nome if com_nomes else a.rm))
        grade = {(m.aluno_id, m.componente): m.valor for m in do_bim}
        linhas = []
        for a in alunos:
            valores = [grade.get((a.pk, c), "") for c in comps]
            qtd = valores.count("I")
            f = getattr(a, "frequencia", None)
            linhas.append({"rm": a.rm, "nome": a.nome if com_nomes else "", "valores": valores, "total_i": qtd,
                           "freq": float(f.percentual) if f else None, "situacao": situacao(qtd, b),
                           "nivel": nivel(qtd), "pk": a.pk})
        contagem = {v: [sum(1 for l in linhas if l["valores"][j] == v) for j in range(len(comps))] for v in VALORES}
        n_pp = sum(1 for l in linhas if l["nivel"] == "pp")
        n_rep = sum(1 for l in linhas if l["nivel"] == "reprovacao")
        dist = {"0": 0, "1": 0, "2": 0, "3": 0, "4 ou mais": 0}
        for l in linhas:
            dist["4 ou mais" if l["total_i"] >= LIMITE_REPROVACAO else str(l["total_i"])] += 1
        rel.bimestres.append(Bimestre(
            numero=b, componentes=comps, linhas=linhas, contagem=contagem,
            kpis={"avaliados": len(linhas), "total_i": sum(contagem["I"]), "com_i": n_pp + n_rep,
                  "sem_i": len(linhas) - n_pp - n_rep, "pp": n_pp, "reprovacao": n_rep, "ativos": ativos,
                  "media_freq": _media([l["freq"] for l in linhas if l["freq"] is not None])},
            distribuicao=dist,
            transferidos=[(a.nome if com_nomes else a.rm) for a in transferidos],
            em_acompanhamento=[(l["nome"] or l["rm"]) for l in sorted(linhas, key=lambda l: -l["total_i"])
                               if l["total_i"]]))
    return rel


def _media(xs):
    return round(sum(xs) / len(xs), 1) if xs else None
