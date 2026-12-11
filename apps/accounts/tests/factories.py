import factory

from apps.accounts.models import User
from apps.organization.tests.factories import SectorFactory, UnitFactory

PASSWORD = "senha-de-teste-123"


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    email = factory.Sequence(lambda n: f"usuario{n}@example.com")
    first_name = "Ana"
    last_name = "Souza"
    unit = factory.SubFactory(UnitFactory)
    sector = factory.SubFactory(SectorFactory)

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        kwargs.setdefault("password", PASSWORD)
        return model_class.objects.create_user(*args, **kwargs)
