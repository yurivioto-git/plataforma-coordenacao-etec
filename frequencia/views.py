from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from buscaativa.mensagens import contatos_whatsapp, texto_padrao
from escola.acesso import cursos_gerenciaveis
from escola.views import alertas_abertos

from . import nsa
from .forms import ImportarForm
from .models import Importacao
from .servicos import CursoNaoCadastrado, importar

TAMANHO_MAXIMO = 15 * 1024 * 1024


def importar_view(request):
    permitidos = cursos_gerenciaveis(request.user)
    if not request.user.is_superuser and not permitidos.exists():
        raise PermissionDenied("Apenas coordenadores podem importar dados.")
    if request.method == "POST":
        form = ImportarForm(request.POST, request.FILES)
        if form.is_valid():
            for arq in form.cleaned_data["arquivos"]:
                if arq.size > TAMANHO_MAXIMO:
                    messages.error(request, f"{arq.name}: arquivo grande demais.")
                    continue
                try:
                    imp, repetido = importar(
                        arq.read(), arq.name, request.user,
                        cursos_permitidos=None if request.user.is_superuser else permitidos,
                        criar_curso=request.user.is_superuser,
                    )
                except (nsa.FormatoInvalido, CursoNaoCadastrado, PermissionError) as e:
                    messages.error(request, f"{arq.name}: {e}")
                    continue
                if repetido:
                    messages.info(request, f"{arq.name}: este arquivo já tinha sido importado.")
                else:
                    messages.success(
                        request, f"{arq.name}: {imp.get_tipo_display()} de {imp.turma} "
                                 f"({imp.alunos} alunos) importada.")
            return redirect("importar")
    else:
        form = ImportarForm()
    recentes = Importacao.objects.filter(turma__curso__in=permitidos).select_related("turma__curso", "importado_por")[:20]
    return render(request, "frequencia/importar.html", {"form": form, "recentes": recentes})


def alertas_view(request):
    lista = alertas_abertos(request.user).prefetch_related("aluno__contatos_familia").order_by("-atrasado", "criado_em")
    curso = request.GET.get("curso")
    if curso:
        lista = lista.filter(aluno__turma__curso_id=curso)
    itens = []
    for alerta in lista:
        a = alerta.aluno
        links = [c for c in contatos_whatsapp(a, texto_padrao(a, alerta)) if c["whatsapp"]]
        itens.append({"alerta": alerta, "aluno": a, "whatsapp": links[0]["whatsapp"] if links else "",
                      "n_contatos": len(links)})
    return render(request, "frequencia/alertas.html", {"itens": itens})
