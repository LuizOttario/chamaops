from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.inventory.csv_files import import_equipment


class Command(BaseCommand):
    help = "Importa equipamentos de um arquivo CSV."

    def add_arguments(self, parser) -> None:
        parser.add_argument("path", type=Path)

    def handle(self, *args, path: Path, **options) -> None:
        try:
            content = path.read_bytes()
        except OSError as error:
            raise CommandError(f"Não foi possível ler o arquivo: {error}") from error
        result = import_equipment(content, actor=None)
        if result.errors:
            lines = [f"Linha {line}: {message}" for line, message in result.errors]
            raise CommandError("\n".join(["Nada foi importado.", *lines]))
        self.stdout.write(f"{result.created} equipamento(s) importado(s).")
