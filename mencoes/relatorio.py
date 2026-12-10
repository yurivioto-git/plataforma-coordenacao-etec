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
    def consolidado(self):
        return consolidar(self) if len(self.bimestres) > 1 else None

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


# ------------------------------------------------------------------------------------------ consolidado
@dataclass
class Consolidado:
    bimestres: list           # números dos bimestres com menções (ex.: [1, 2, 3])
    componentes: list
    linhas: list              # um dict por aluno (ver consolidar)
    kpis: dict
    por_componente: dict      # {"acumulado": [alunos], "persistente": [alunos], "ultimo": [alunos]}
    ultimo: int


def consolidar(rel):
    """Visão do ano todo por aluno. Dois cenários, porque somar bimestres sem critério contaria duas vezes o mesmo
    componente: “hoje” = I no último bimestre importado; “acumulado” = componentes DISTINTOS com I em qualquer
    bimestre (pior cenário, sem considerar recuperação). “Persistente” = I em 2 ou mais bimestres."""
    if not rel.bimestres:
        return None
    nums = [b.numero for b in rel.bimestres]
    ultimo = nums[-1]
    comps = []
    for b in reversed(rel.bimestres):  # ordem do PDF mais recente primeiro
        for c in b.componentes:
            if c not in comps:
                comps.append(c)
    alunos = {}
    for b in rel.bimestres:
        for l in b.linhas:
            a = alunos.setdefault(l["pk"], {"rm": l["rm"], "nome": l["nome"], "pk": l["pk"], "grade": {}})
            a["grade"][b.numero] = dict(zip(b.componentes, l["valores"]))
    linhas = []
    for a in alunos.values():
        g = a["grade"]
        i_bim = [(sum(1 for v in g[n].values() if v == "I") if n in g else None) for n in nums]
        acumulado = [c for c in comps if any(g.get(n, {}).get(c) == "I" for n in nums)]
        persist = [c for c in comps if sum(1 for n in nums if g.get(n, {}).get(c) == "I") >= 2]
        presentes = [x for x in i_bim if x is not None]
        hoje = i_bim[-1] if i_bim[-1] is not None else (presentes[-1] if presentes else 0)
        tend = ""
        if len(presentes) >= 2:
            tend = "piorou" if presentes[-1] > presentes[-2] else "melhorou" if presentes[-1] < presentes[-2] else "igual"
        linhas.append({
            "rm": a["rm"], "nome": a["nome"], "pk": a["pk"], "i_por_bim": i_bim, "hoje": hoje,
            "acumulado": acumulado, "persistentes": persist, "tendencia": tend,
            "situacao_hoje": situacao(hoje, ultimo), "nivel_hoje": nivel(hoje),
            "situacao_cons": situacao(len(acumulado), ultimo), "nivel_cons": nivel(len(acumulado)),
        })
    linhas.sort(key=lambda l: (-len(l["acumulado"]), -l["hoje"], l["nome"] or l["rm"]))
    def conta(campo, valor):
        return sum(1 for l in linhas if l[campo] == valor)
    kpis = {
        "avaliados": len(linhas),
        "hoje_pp": conta("nivel_hoje", "pp"), "hoje_rep": conta("nivel_hoje", "reprovacao"),
        "cons_pp": conta("nivel_cons", "pp"), "cons_rep": conta("nivel_cons", "reprovacao"),
        "piorou": conta("tendencia", "piorou"), "melhorou": conta("tendencia", "melhorou"),
        "persistentes": sum(1 for l in linhas if l["persistentes"]),
        "pioraram_de_nivel": sum(1 for l in linhas if l["nivel_cons"] != l["nivel_hoje"]),
    }
    por = {
        "acumulado": [sum(1 for l in linhas if c in l["acumulado"]) for c in comps],
        "persistente": [sum(1 for l in linhas if c in l["persistentes"]) for c in comps],
        "ultimo": [sum(1 for a in alunos.values() if a["grade"].get(ultimo, {}).get(c) == "I") for c in comps],
    }
    return Consolidado(bimestres=nums, componentes=comps, linhas=linhas, kpis=kpis, por_componente=por, ultimo=ultimo)


def resumo_painel(turma):
    """Números do Painel: consolidado acumulado até a data (pior cenário dos bimestres importados) e “hoje”
    (último bimestre), só dos alunos ativos. None se não há menções."""
    rel = montar(turma)
    cons = consolidar(rel)
    if not cons:
        return None
    ativos = set(turma.alunos.filter(situacao=Aluno.Situacao.ATIVO).values_list("pk", flat=True))
    ls = [l for l in cons.linhas if l["pk"] in ativos]
    cont = lambda campo, v: sum(1 for l in ls if l[campo] == v)
    return {
        "bimestres": cons.bimestres, "ultimo": cons.ultimo, "avaliados": len(ls),
        "cons_pp": cont("nivel_cons", "pp"), "cons_rep": cont("nivel_cons", "reprovacao"),
        "hoje_pp": cont("nivel_hoje", "pp"), "hoje_rep": cont("nivel_hoje", "reprovacao"),
        "com_i": sum(1 for l in ls if l["acumulado"]),
        "varios": len(cons.bimestres) > 1,
    }
