"""Gera planilhas no formato do NSA com dados FICTÍCIOS, para os testes."""
from datetime import datetime
from io import BytesIO

import openpyxl

HAB = "DESENVOLVIMENTO DE SISTEMAS - MTEC - AMS - ANP"


def relacao(alunos, turma="TURMA A", serie="1 SERIE", ano=2027, hab=HAB, letivo=None):
    letivo = letivo or ano
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Relação de Faltas"])
    ws.append([f"Habilitação: {hab} Turma: {turma} Semestre:  Ano: {ano} Módulo/Série: {serie} "
               f"Componente Curricular:  Período: 11/02/{letivo} a 20/03/{letivo}"])
    ws.append([])
    ws.append(["RM", "NOME", "AULAS", "FALTAS", "FREQ. %", "MATRÍCULA"])
    for rm, nome, aulas, faltas in alunos:
        ws.append([rm, nome, aulas, faltas, 100 * (aulas - faltas) / aulas, datetime(letivo, 1, 20)])
    b = BytesIO()
    wb.save(b)
    return b.getvalue()


def diaria(alunos, datas=("16/03", "17/03", "18/03", "19/03", "20/03"), turma="TURMA A", ano=2027, hab=HAB):
    """alunos: [(rm, nome, {componente: [faltas por data ou None]})]"""
    wb = openpyxl.Workbook()
    ws = wb.active
    for _ in range(3):
        ws.append([])
    ws.append([None, None, "Relação diária de Faltas"])
    ws.append([])
    ws.append([None, f"Habilitação: {hab}  {turma}  Semestre:   Ano: {ano}  Módulo/Série: 1 SERIE"])
    ws.append([])
    ws.append([None, None, f"Componente:     Intervalo de pesquisa: 16/03/{ano} a 20/03/{ano}"])
    ws.append([])
    ws.append([])
    n = len(datas)
    ws.append([None, None, "RM", None, None, "NOME", "COMPONENTE", None, None, None, "FALTAS"] + [None] * (n - 1) + ["TOTAIS"])
    ws.append([None] * 10 + list(datas) + ["FALTAS", "AULAS", "FREQ %"])
    for rm, nome, comps in alunos:
        primeiro = True
        for comp, valores in comps.items():
            cel = ["" if v is None else str(v) for v in valores]
            faltas = sum(v for v in valores if v)
            aulas = 2 * sum(1 for v in valores if v is not None)
            freq = f"{100 * (aulas - faltas) / aulas:.2f} %".replace(".", ",")
            ws.append([None, None, rm if primeiro else None, None, None, nome if primeiro else None, comp,
                       None, None, None] + cel + [f"{faltas},00", f"{aulas},00", freq])
            primeiro = False
        ws.append([None] * 6 + ["Total"] + [None] * 3 + ["0,00"] * n)
    b = BytesIO()
    wb.save(b)
    return b.getvalue()
