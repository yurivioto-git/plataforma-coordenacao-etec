"""Rascunhos de mensagem para a família. O envio é sempre feito por uma pessoa."""
import re
from urllib.parse import quote

from django.conf import settings


def texto_padrao(aluno, alerta=None):
    primeiro = aluno.nome.split()[0].title()
    motivo = alerta.detalhe.lower() if alerta else "faltas recentes"
    return (
        f"Olá! Aqui é a Coordenação do curso {aluno.turma.curso.nome} da {settings.NOME_ESCOLA}. "
        f"Estamos acompanhando a frequência de {primeiro} ({aluno.turma.rotulo}) e notamos {motivo}. "
        "Está tudo bem? Podemos conversar para entender a situação e ajudar no que for preciso?"
    )


def link_whatsapp(telefone, texto):
    numeros = re.sub(r"\D", "", telefone or "")
    if not numeros:
        return ""
    if len(numeros) in (10, 11):
        numeros = "55" + numeros
    return f"https://wa.me/{numeros}?text={quote(texto)}"


def link_email(email, texto, assunto="Acompanhamento de frequência"):
    if not email:
        return ""
    return f"mailto:{email}?subject={quote(assunto)}&body={quote(texto)}"
