from django.contrib.auth.backends import AllowAllUsersModelBackend


class ModelBackendComAvisos(AllowAllUsersModelBackend):
    """Deixa o formulário de login reconhecer contas ainda inativas (para dizer “aguardando aprovação”),
    mas nunca mantém sessão de usuário inativo: se o admin desativar alguém, a sessão cai."""

    def get_user(self, user_id):
        user = super().get_user(user_id)
        return user if user is not None and user.is_active else None
