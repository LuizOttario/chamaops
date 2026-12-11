from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email: str, password: str | None = None, **extra_fields) -> "User":
        if not email:
            raise ValueError("O e-mail é obrigatório.")
        user = self.model(email=email.lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra_fields) -> "User":
        extra_fields |= {"is_staff": True, "is_superuser": True, "role": User.Role.ADMIN}
        return self.create_user(email, password, **extra_fields)

    def get_by_natural_key(self, email: str) -> "User":
        return self.get(email__iexact=email)


class User(AbstractUser):
    class Role(models.TextChoices):
        REQUESTER = "requester", _("Solicitante")
        TECHNICIAN = "technician", _("Técnico")
        SUPERVISOR = "supervisor", _("Supervisor")
        ADMIN = "admin", _("Administrador")

    username = None
    email = models.EmailField(_("e-mail"), unique=True)
    role = models.CharField(_("perfil"), max_length=20, choices=Role, default=Role.REQUESTER)
    # Nulos no banco porque o primeiro administrador nasce antes de existir qualquer unidade.
    unit = models.ForeignKey(
        "organization.Unit",
        verbose_name=_("unidade"),
        on_delete=models.PROTECT,
        related_name="users",
        null=True,
    )
    sector = models.ForeignKey(
        "organization.Sector",
        verbose_name=_("setor"),
        on_delete=models.PROTECT,
        related_name="users",
        null=True,
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        verbose_name = _("usuário")
        verbose_name_plural = _("usuários")
        ordering = ["email"]
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="user_email_ci_unique",
                violation_error_message=_("Já existe um usuário com este e-mail."),
            ),
        ]

    def __str__(self) -> str:
        return self.get_full_name() or self.email

    @property
    def is_support(self) -> bool:
        return self.role != self.Role.REQUESTER

    @property
    def can_see_dashboard(self) -> bool:
        return self.role in {self.Role.SUPERVISOR, self.Role.ADMIN}
