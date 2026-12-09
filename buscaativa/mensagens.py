"""Rascunhos de mensagem para a família. O envio é sempre feito por uma pessoa."""
import re
from urllib.parse import quote

from django.conf import settings


def _risco(aluno):
    try:
        return aluno.risco_mencoes
    except Exception:  # RelatedObjectDoesNotExist
        return None


def motivos(aluno):
    """Frases sobre faltas e menções do aluno, a partir dos alertas abertos e do risco por menções."""
    itens = []
    abertos = {a.tipo: a for a in aluno.alertas.all() if a.resolvido_em is None}
    freq = abertos.get("frequencia")
    if freq:
        f = getattr(aluno, "frequencia", None)
        minimo = settings.ALERTA_FREQUENCIA_MINIMA
        itens.append(f"a frequência está em {str(f.percentual).replace('.', ',')}% (o mínimo é {minimo}%)"
                     if f else freq.detalhe.lower())
    seguidas = abertos.get("consecutivas")
    if seguidas:
        f = getattr(aluno, "frequencia", None)
        n = f.faltas_consecutivas if f and f.faltas_consecutivas else None
        itens.append(f"faltou {n} dias letivos seguidos" if n else seguidas.detalhe.lower())
    r = _risco(aluno)
    if r and r.quantidade_i:
        n = r.quantidade_i
        comps = ", ".join(r.lista_i)
        frase = (f"{'teve menção I (insatisfatória)' if n == 1 else f'teve menção I (insatisfatória) em {n} componentes'}"
                 f" no {r.bimestre}º bimestre: {comps}")
        itens.append(frase)
    return itens


def explicacao_mencoes(aluno):
    r = _risco(aluno)
    if not r or not r.quantidade_i:
        return ""
    if r.bimestre == 4:
        return ("No resultado final, até 3 componentes com I significam Progressão Parcial "
                "(o aluno segue, mas precisa recuperar esses componentes); 4 ou mais significam retenção.")
    if r.quantidade_i >= 4:
        return ("Se o ano terminar com 4 ou mais componentes com I, o aluno fica retido na série. "
                "Ainda dá tempo de recuperar, e queremos ajudar nisso.")
    return ("Se o ano terminar com até 3 componentes com I, o aluno segue para a próxima série, mas com "
            "Progressão Parcial (terá que recuperar esses componentes). Ainda dá tempo de melhorar!")


def texto_padrao(aluno, alerta=None):
    primeiro = aluno.nome.split()[0].title()
    itens = motivos(aluno)
    inicio = (f"Olá! Aqui é a Coordenação do curso {aluno.turma.curso.nome} da {settings.NOME_ESCOLA}. "
              f"Estamos acompanhando {primeiro} ({aluno.turma.rotulo})")
    if not itens:
        motivo = alerta.detalhe.lower() if alerta else "faltas recentes"
        return (f"{inicio} e notamos {motivo}. "
                "Está tudo bem? Podemos conversar para entender a situação e ajudar no que for preciso?")
    if len(itens) == 1:
        corpo = (f" e notamos que {primeiro} {itens[0]}." if itens[0].startswith(("teve", "faltou"))
                 else f" e notamos que {itens[0]}.")
    else:
        corpo = " e gostaríamos de conversar sobre:\n" + "\n".join(f"• {i[0].upper()}{i[1:]};" for i in itens)
    expl = explicacao_mencoes(aluno)
    return (inicio + corpo + (f"\n\n{expl}" if expl else "") +
            "\n\nEstá tudo bem? Podemos conversar para entender a situação e combinar como ajudar?")


def link_whatsapp(telefone, texto):
    numeros = re.sub(r"\D", "", telefone or "")
    if not numeros:
        return ""
    if len(numeros) in (10, 11):
        numeros = "55" + numeros
    return f"https://wa.me/{numeros}?text={quote(texto)}"


def contatos_whatsapp(aluno, texto):
    """Um link de WhatsApp por contato da família cadastrado (cai no telefone antigo se não houver)."""
    lista = []
    for c in aluno.contatos_familia.all():
        lista.append({"contato": c, "whatsapp": link_whatsapp(c.telefone, texto) if c.whatsapp else "",
                      "ligar": "tel:" + re.sub(r"\D", "", c.telefone)})
    if not lista and aluno.telefone_responsavel:
        lista.append({"contato": None, "whatsapp": link_whatsapp(aluno.telefone_responsavel, texto), "ligar": ""})
    return lista


def link_email(email, texto, assunto="Acompanhamento escolar"):
    if not email:
        return ""
    return f"mailto:{email}?subject={quote(assunto)}&body={quote(texto)}"
