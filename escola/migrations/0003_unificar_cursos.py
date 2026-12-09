"""Preenche o ano letivo das turmas e junta cursos com a mesma habilitação grafada de formas diferentes."""
from django.db import migrations


def _mesma(a, b):
    a, b = " ".join(a.upper().split()), " ".join(b.upper().split())
    return a == b or a.startswith(b + " -") or b.startswith(a + " -")


def avancar(apps, schema_editor):
    Curso = apps.get_model("escola", "Curso")
    Turma = apps.get_model("escola", "Turma")
    Importacao = apps.get_model("frequencia", "Importacao")

    for t in Turma.objects.all():
        imp = Importacao.objects.filter(turma=t).order_by("-periodo_fim").first()
        if imp and (imp.periodo_fim or imp.periodo_inicio):
            t.ano_letivo = (imp.periodo_fim or imp.periodo_inicio).year
            t.save(update_fields=["ano_letivo"])

    while True:
        cursos = list(Curso.objects.order_by("id"))
        par = next(((a, b) for a in cursos for b in cursos if a.id < b.id and _mesma(a.habilitacao_nsa, b.habilitacao_nsa)), None)
        if not par:
            break
        a, b = par
        # Mantém a grafia mais curta como principal.
        manter, sair = (a, b) if len(a.habilitacao_nsa) <= len(b.habilitacao_nsa) else (b, a)
        for t in Turma.objects.filter(curso=sair):
            if not Turma.objects.filter(curso=manter, ano=t.ano, serie=t.serie, nome=t.nome).exists():
                t.curso = manter
                t.save(update_fields=["curso"])
        manter.coordenadores.add(*sair.coordenadores.all())
        manter.leitores.add(*sair.leitores.all())
        grafias = [g.strip() for g in (manter.apelidos_nsa or "").splitlines() if g.strip()]
        for g in [sair.habilitacao_nsa] + [g.strip() for g in (sair.apelidos_nsa or "").splitlines() if g.strip()]:
            if g.upper() not in (x.upper() for x in grafias + [manter.habilitacao_nsa]):
                grafias.append(g)
        manter.apelidos_nsa = "\n".join(grafias)
        manter.save()
        if Turma.objects.filter(curso=sair).exists():
            break  # turmas duplicadas: deixa para revisão manual no admin
        sair.delete()

class Migration(migrations.Migration):
    dependencies = [
        ("escola", "0002_turma_ano_letivo_e_grafias"),
        ("frequencia", "0001_initial"),
    ]
    operations = [migrations.RunPython(avancar, migrations.RunPython.noop)]
