def primeiro_acesso(request):
    if request.path.startswith("/contas/login"):
        from .primeiro_acesso import precisa_configurar
        return {"primeiro_acesso": precisa_configurar()}
    return {}
