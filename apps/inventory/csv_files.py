"""Importação e exportação do inventário em CSV."""

import csv
import io
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.db import models, transaction

from apps.accounts.models import User
from apps.organization.models import Sector, Unit

from .models import Equipment
from .services import save_equipment

# Coluna do arquivo -> campo do model.
COLUMNS = {
    "patrimonio": "asset_tag",
    "tipo": "type",
    "marca": "brand",
    "modelo": "model",
    "numero_serie": "serial_number",
    "hostname": "hostname",
    "ip": "ip_address",
    "mac": "mac_address",
    "sistema": "operating_system",
    "situacao": "status",
    "unidade": "unit",
    "setor": "sector",
    "responsavel": "responsible",
    "compra": "purchased_on",
    "garantia": "warranty_until",
    "observacoes": "notes",
}
HEADERS = {name: column for column, name in COLUMNS.items()}
REQUIRED = {"patrimonio", "tipo", "unidade"}
# O Excel executa como fórmula o texto que começa assim.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


@dataclass
class ImportResult:
    created: int = 0
    errors: list[tuple[int, str]] = field(default_factory=list)  # (linha, mensagem)


class RowError(Exception):
    pass


def import_equipment(content: bytes, actor: User | None) -> ImportResult:
    """Importa tudo ou nada: havendo qualquer erro, só devolve a lista deles."""
    result = ImportResult()
    text = _decode(content)
    delimiter = ";" if ";" in text.partition("\n")[0] else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    headers = {name.strip().lower() for name in reader.fieldnames or []}
    if missing := sorted(REQUIRED - headers):
        result.errors.append((1, f"Faltam as colunas: {', '.join(missing)}."))
        return result

    read_row = _RowReader()
    equipment = []
    try:
        for row in reader:
            try:
                equipment.append(read_row(row))
            except RowError as error:
                result.errors += [(reader.line_num, message) for message in error.args]
    except csv.Error:
        result.errors.append((reader.line_num, "O arquivo não é um CSV válido."))
    if not equipment and not result.errors:
        result.errors.append((1, "O arquivo não tem nenhum equipamento."))
    if result.errors:
        return result

    with transaction.atomic():
        for item in equipment:
            save_equipment(item, actor)
    result.created = len(equipment)
    return result


def export_equipment(items: Iterable[Equipment]) -> str:
    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(COLUMNS)
    for item in items:
        writer.writerow(_cell(item, name) for name in COLUMNS.values())
    # A marca no início faz o Excel reconhecer os acentos.
    return "﻿" + output.getvalue()


class _RowReader:
    """Transforma linhas em equipamentos, sem consultar o banco a cada uma."""

    def __init__(self) -> None:
        self.tags = set(Equipment.objects.values_list("asset_tag", flat=True))
        self.lookups = {
            "unit": {unit.name.lower(): unit for unit in Unit.objects.all()},
            "sector": {sector.name.lower(): sector for sector in Sector.objects.all()},
            "responsible": {user.email.lower(): user for user in User.objects.all()},
        }

    def __call__(self, row: dict) -> Equipment:
        errors = []
        values = {}
        # Em linha com colunas demais, o DictReader guarda a sobra na chave None.
        if None in row:
            raise RowError("Há mais colunas do que no cabeçalho.")
        for column, text in row.items():
            name = COLUMNS.get(column.strip().lower())
            text = _clean(text)
            if not name or not text:
                continue
            try:
                values[name] = self._convert(name, text)
            except ValueError as error:
                errors.append(f"{column.strip()}: {error}")
        equipment = Equipment(**values)
        try:
            # Os relacionamentos já vieram do banco; conferir de novo custaria uma consulta cada.
            equipment.clean_fields(exclude=[*self.lookups])
        except ValidationError as error:
            for name, messages in error.message_dict.items():
                # Um valor que não pôde ser convertido já tem a sua mensagem.
                if not any(item.startswith(HEADERS[name]) for item in errors):
                    errors.append(f"{HEADERS[name]}: {' '.join(messages)}")
        if "unit" not in values and not any(item.startswith("unidade") for item in errors):
            errors.append("unidade: Este campo é obrigatório.")
        if equipment.asset_tag in self.tags:
            errors.append(f"patrimonio: {equipment.asset_tag} já está cadastrado ou se repete.")
        if errors:
            raise RowError(*errors)
        self.tags.add(equipment.asset_tag)
        return equipment

    def _convert(self, name: str, text: str):
        if name in self.lookups:
            if found := self.lookups[name].get(text.lower()):
                return found
            raise ValueError(f"“{text}” não está cadastrado.")
        model_field = Equipment._meta.get_field(name)
        if model_field.choices:
            for value, label in model_field.choices:
                if text.lower() in {value, str(label).lower()}:
                    return value
            raise ValueError(f"“{text}” não é uma opção válida.")
        if isinstance(model_field, models.DateField):
            return _parse_date(text)
        return text


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")  # Excel em português


def _parse_date(text: str) -> date:
    for pattern in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    raise ValueError(f"“{text}” não é uma data no formato dd/mm/aaaa.")


def _clean(text: str | None) -> str:
    text = (text or "").strip()
    # Desfaz a proteção contra fórmulas de um arquivo que nós exportamos.
    return text[1:] if text.startswith("'") and text[1:].startswith(FORMULA_STARTS) else text


def _cell(item: Equipment, name: str) -> str:
    value = getattr(item, name)
    if name in {"type", "status"}:
        value = getattr(item, f"get_{name}_display")()
    elif name == "responsible" and value:
        value = value.email
    elif isinstance(value, date):
        value = f"{value:%d/%m/%Y}"
    text = str(value or "")
    return f"'{text}" if text.startswith(FORMULA_STARTS) else text
