from .models import Perfil


def pendencias(request):
    """Quantidade de cadastros e pedidos de senha esperando o administrador (aparece no menu)."""
    u = getattr(request, "user", None)
    if not u or not u.is_authenticated or not u.is_superuser:
        return {}
    return {
        "n_cadastros_pendentes": Perfil.objects.filter(status=Perfil.Status.PENDENTE).count(),
        "n_senhas_pedidas": Perfil.objects.filter(redefinicao_solicitada_em__isnull=False).count(),
    }
