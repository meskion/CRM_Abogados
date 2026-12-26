import json
import os
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import DemoSeedRecord
from agenda.models import Task
from budgets.models import Budget, BudgetLine
from clients.models import Client
from documents.file_access import DEMO_DOCUMENTS_DIR, demo_document_name
from documents.models import Document
from matters.models import Matter


DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "demo.json"


def get_seeded_object(key, model, create, legacy_lookup=None):
    record = DemoSeedRecord.objects.filter(pk=key).first()
    if record:
        if record.content_type != ContentType.objects.get_for_model(model):
            raise CommandError(f"El identificador de demo {key} tiene un tipo incorrecto.")
        instance = record.content_object
        if instance is not None:
            return instance, False

    instance = None
    if legacy_lookup:
        matches = model.objects.filter(**legacy_lookup)
        if matches.count() > 1:
            raise CommandError(f"No se puede identificar de forma inequívoca el registro de demo {key}.")
        instance = matches.first()

    created = instance is None
    if created:
        instance = create()
    DemoSeedRecord.objects.update_or_create(
        pk=key,
        defaults={"content_object": instance},
    )
    return instance, created


class Command(BaseCommand):
    help = "Crea cuentas y registros completamente ficticios para probar la demo."

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            with DATA_PATH.open(encoding="utf-8") as data_file:
                data = json.load(data_file)
        except (OSError, json.JSONDecodeError) as error:
            raise CommandError(f"No se pueden leer los datos de demostración: {error}") from error

        user_model = get_user_model()
        username = os.environ.get("DEMO_USERNAME", "demo")
        password = os.environ.get("DEMO_PASSWORD", "demo-abogados-2026")
        other_usernames = {user["username"] for user in data["users"] if user["key"] != "demo"}
        if username in other_usernames:
            raise CommandError("DEMO_USERNAME no puede coincidir con otra cuenta de demostración.")

        users = {}
        for sample in data["users"]:
            account_name = username if sample["key"] == "demo" else sample["username"]

            def create_user():
                return user_model.objects.create_user(
                    username=account_name,
                    password=password,
                    first_name=sample["first_name"],
                    last_name=sample["last_name"],
                    email=sample["email"],
                    is_staff=sample["is_staff"],
                )

            users[sample["key"]], _ = get_seeded_object(
                f"user:{sample['key']}",
                user_model,
                create_user,
                legacy_lookup={"username": account_name},
            )

        author = users["demo"]
        today = timezone.localdate()
        for sample in data["clients"]:
            client_data = sample["client"]
            client, _ = get_seeded_object(
                f"client:{sample['key']}",
                Client,
                lambda: Client.objects.create(**client_data, created_by=author, updated_by=author),
                legacy_lookup={"full_name": client_data["full_name"]} if sample.get("legacy_client") else None,
            )
            matter_data = sample["matter"]

            def create_matter():
                if Matter.objects.filter(reference=matter_data["reference"]).exists():
                    raise CommandError(
                        f"Ya existe un expediente con la referencia {matter_data['reference']}; "
                        "no se puede asociar automáticamente a la demo."
                    )
                return Matter.objects.create(**matter_data, client=client, created_by=author, updated_by=author)

            matter, _ = get_seeded_object(
                f"matter:{sample['key']}",
                Matter,
                create_matter,
                legacy_lookup={"reference": matter_data["reference"]} if sample.get("legacy_matter") else None,
            )
            try:
                document_name = demo_document_name(sample["key"])
            except ValueError as error:
                raise CommandError(str(error)) from error
            if not (DEMO_DOCUMENTS_DIR / f"{sample['key']}.docx").is_file():
                raise CommandError(f"Falta el documento de demostración del expediente {matter_data['reference']}.")
            get_seeded_object(
                f"document:{sample['key']}",
                Document,
                lambda: Document.objects.create(
                    client=matter.client,
                    matter=matter,
                    title=f"Nota de trabajo: {matter_data['title']}",
                    original_filename=f"expediente-{sample['key']}.docx",
                    file=document_name,
                    notes="Documento ficticio de demostración.",
                    uploaded_by=author,
                ),
            )
            budget_data = sample["budget"]

            def create_budget():
                budget = Budget.objects.create(
                    client=matter.client,
                    matter=matter,
                    date=today + timedelta(days=budget_data["date_offset"]),
                    status=budget_data["status"],
                    vat_rate=budget_data["vat_rate"],
                    notes=budget_data["notes"],
                    created_by=author,
                    updated_by=author,
                )
                BudgetLine.objects.bulk_create(
                    [BudgetLine(budget=budget, **line) for line in budget_data["lines"]]
                )
                return budget

            get_seeded_object(f"budget:{sample['key']}", Budget, create_budget)

            for task_data in sample["tasks"]:
                assignee = users[task_data["assignee"]]
                get_seeded_object(
                    f"task:{sample['key']}:{task_data['key']}",
                    Task,
                    lambda: Task.objects.create(
                        title=task_data["title"],
                        description=task_data["description"],
                        matter=matter,
                        assignee=assignee,
                        due_date=today + timedelta(days=task_data["due_date_offset"]),
                        status=task_data["status"],
                        priority=task_data["priority"],
                        created_by=author,
                        updated_by=author,
                    ),
                )

        self.stdout.write(
            self.style.SUCCESS(
                "Demo lista. Se han preparado los datos ficticios sin modificar los registros existentes."
            )
        )
