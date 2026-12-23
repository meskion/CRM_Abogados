import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from clients.models import Client
from matters.models import Matter


class Command(BaseCommand):
    help = "Crea cuentas y registros completamente ficticios para probar la demo."

    @transaction.atomic
    def handle(self, *args, **options):
        user_model = get_user_model()
        username = os.environ.get("DEMO_USERNAME", "demo")
        password = os.environ.get("DEMO_PASSWORD", "demo-abogados-2026")
        if username == "demo_admin":
            raise CommandError("DEMO_USERNAME no puede coincidir con demo_admin.")
        user, created = user_model.objects.get_or_create(
            username=username,
            defaults={"email": "demo@example.test"},
        )
        if created:
            user.set_password(password)
            user.save(update_fields=["password"])
        admin, created = user_model.objects.get_or_create(
            username="demo_admin",
            defaults={"email": "demo-admin@example.test", "is_staff": True},
        )
        if created:
            admin.set_password(password)
            admin.save(update_fields=["password"])

        sample_clients = [
            {
                "full_name": "Lucía Martín Ríos",
                "email": "lucia.martin@example.test",
                "phone": "+34 600 000 101",
                "status": Client.Status.ACTIVE,
                "notes": "Datos inventados para la demostración.",
            },
            {
                "full_name": "Talleres Brisa, S.L.",
                "email": "contacto@talleres-brisa.example.test",
                "phone": "+34 600 000 202",
                "status": Client.Status.ACTIVE,
                "notes": "Empresa ficticia creada para probar la ficha.",
            },
            {
                "full_name": "Mateo Soler Vega",
                "email": "mateo.soler@example.test",
                "phone": "+34 600 000 303",
                "status": Client.Status.PROSPECT,
                "notes": "Cliente potencial ficticio.",
            },
        ]

        clients = {}
        for sample in sample_clients:
            values = {
                **sample,
                "created_by": user,
                "updated_by": user,
            }
            client, _ = Client.objects.get_or_create(
                full_name=sample["full_name"],
                defaults=values,
            )
            clients[sample["full_name"]] = client

        sample_matters = [
            {
                "reference": "2026-001",
                "title": "Reclamación de cantidad",
                "client": clients["Lucía Martín Ríos"],
                "description": "Asunto ficticio para probar la relación entre cliente y expediente.",
                "status": Matter.Status.OPEN,
            },
            {
                "reference": "2026-002",
                "title": "Revisión de contrato mercantil",
                "client": clients["Talleres Brisa, S.L."],
                "description": "Expediente de ejemplo con información inventada.",
                "status": Matter.Status.IN_PROGRESS,
            },
        ]
        for sample in sample_matters:
            Matter.objects.get_or_create(
                reference=sample["reference"],
                defaults={
                    **sample,
                    "created_by": user,
                    "updated_by": user,
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo lista. Cuentas iniciales: {username} y demo_admin. Las cuentas existentes no se modifican."
            )
        )
