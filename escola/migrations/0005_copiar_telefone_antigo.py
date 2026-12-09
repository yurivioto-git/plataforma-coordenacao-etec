from django.db import migrations


def copiar(apps, schema_editor):
    Aluno = apps.get_model("escola", "Aluno")
    Contato = apps.get_model("escola", "ContatoResponsavel")
    for a in Aluno.objects.exclude(telefone_responsavel=""):
        if not Contato.objects.filter(aluno=a).exists():
            Contato.objects.create(aluno=a, nome=a.responsavel or "Responsável", parentesco="responsavel",
                                   telefone=a.telefone_responsavel)


class Migration(migrations.Migration):
    dependencies = [("escola", "0004_contatos_responsavel")]
    operations = [migrations.RunPython(copiar, migrations.RunPython.noop)]
