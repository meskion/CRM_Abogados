import hashlib
import json
import logging
from datetime import date, datetime, time, timedelta
from http.client import HTTPException
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.db import transaction
from django.utils import timezone

from .models import CalculatedDeadline, Event


logger = logging.getLogger(__name__)
API_URL = "https://datos.juntadeandalucia.es/api/v0/work-calendar/"


class CalendarError(Exception):
    pass


class CalendarUnavailable(CalendarError):
    pass


def fetch_json(path, parameters):
    url = API_URL + path + "?" + urlencode(parameters)
    try:
        with urlopen(Request(url, headers={"Accept": "application/json"}), timeout=5) as response:
            data = response.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise CalendarError("La respuesta del calendario es demasiado grande.")
        return json.loads(data)
    except (URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError, OSError, HTTPException) as exc:
        logger.warning("No se pudo consultar el calendario de Andalucía: %s", exc)
        raise CalendarUnavailable("No se pudo consultar la API de festivos de Andalucía.") from exc


class AndalusianCalendar:
    def __init__(self):
        self._municipalities = {}
        self._holidays = {}

    def municipalities(self, province):
        if province in self._municipalities:
            return self._municipalities[province]
        data = fetch_json("get/search_municipality", {"province": province})
        if not isinstance(data, dict) or not isinstance(data.get("result"), list):
            raise CalendarError("La API no ha devuelto una lista válida de municipios.")
        names = {name.strip().upper() for name in data["result"] if isinstance(name, str) and name.strip()}
        if not names:
            raise CalendarError("La API no ha devuelto municipios para esta provincia.")
        self._municipalities[province] = names
        return self._municipalities[province]

    def holidays(self, province, municipality, year):
        key = (province, municipality, year)
        if key in self._holidays:
            return self._holidays[key]
        if municipality not in self.municipalities(province):
            raise CalendarError("El municipio no figura en la provincia indicada en la API.")
        data = fetch_json("get/search_calendar", {
            "province": province, "municipality": municipality, "year": str(year),
        })
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise CalendarError("La API no ha devuelto un calendario válido.")
        holidays = []
        types = set()
        for item in data["results"]:
            if not isinstance(item, dict):
                raise CalendarError("La API ha devuelto un festivo no válido.")
            kind = item.get("type")
            try:
                day = date.fromisoformat(item["dateformat"][:10])
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                raise CalendarError("La API ha devuelto una fecha de festivo no válida.") from exc
            if day.year != year or kind not in {"LABORAL", "LOCAL"}:
                raise CalendarError("La API ha devuelto un festivo fuera del calendario solicitado.")
            if kind == "LOCAL" and (
                str(item.get("province", "")).strip().upper() != province
                or str(item.get("municipality", "")).strip().upper() != municipality
            ):
                raise CalendarError("La API ha devuelto un festivo de otro municipio.")
            types.add(kind)
            holidays.append((day.isoformat(), kind, str(item.get("description", ""))))
        if types != {"LABORAL", "LOCAL"}:
            raise CalendarError("Faltan festivos laborales o locales para el municipio y año indicados.")
        self._holidays[key] = tuple(sorted(holidays))
        return self._holidays[key]


def calculate_deadline(notification_date, working_days, province, municipality, calendar):
    if not 1 <= working_days <= 60:
        raise CalendarError("El plazo debe tener entre 1 y 60 días hábiles.")
    if province not in CalculatedDeadline.Province.values:
        raise CalendarError("La provincia no pertenece al ámbito admitido.")
    municipality = municipality.strip().upper()
    if not municipality:
        raise CalendarError("Indica el municipio del órgano judicial.")
    day = notification_date
    years = {}
    excluded = []
    remaining = working_days
    try:
        while remaining:
            day += timedelta(days=1)
            if day.year not in years:
                years[day.year] = calendar.holidays(province, municipality, day.year)
            holidays = {entry[0]: entry[2] for entry in years[day.year]}
            if day.weekday() >= 5:
                reason = "Fin de semana"
            elif day.month == 8:
                reason = "Agosto inhábil"
            elif (day.month == 12 and day.day >= 24) or (day.month == 1 and day.day <= 6):
                reason = "Período navideño inhábil"
            elif day.isoformat() in holidays:
                reason = holidays[day.isoformat()] or "Festivo"
            else:
                reason = None
            if reason:
                excluded.append({"date": day, "reason": reason})
            else:
                remaining -= 1
    except OverflowError as exc:
        raise CalendarError("La fecha excede el intervalo admitido.") from exc
    snapshot = json.dumps(years, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return day, hashlib.sha256(snapshot.encode("utf-8")).hexdigest(), excluded


def deadline_datetime(day):
    return timezone.make_aware(datetime.combine(day, time.min), timezone.get_current_timezone())


def refresh_deadlines(user, matter=None):
    deadlines = CalculatedDeadline.objects.filter(
        event__assignee=user, event__deleted_at__isnull=True,
        event__matter__deleted_at__isnull=True, event__matter__client__deleted_at__isnull=True,
    ).select_related("event")
    if matter is not None:
        deadlines = deadlines.filter(event__matter=matter)
    calendar = AndalusianCalendar()
    unavailable = None
    for deadline in deadlines:
        values = {
            "notification_date": deadline.notification_date,
            "working_days": deadline.working_days,
            "province": deadline.province,
            "municipality": deadline.municipality,
        }
        try:
            if unavailable is not None:
                raise unavailable
            result, fingerprint, _ = calculate_deadline(**values, calendar=calendar)
        except CalendarError as exc:
            if isinstance(exc, CalendarUnavailable):
                unavailable = exc
            CalculatedDeadline.objects.filter(pk=deadline.pk, event__assignee=user, **values).update(last_error=str(exc))
            continue
        with transaction.atomic():
            event = Event.objects.select_for_update(of=("self",)).filter(pk=deadline.event_id, assignee=user).first()
            if event is None:
                continue
            current = CalculatedDeadline.objects.select_for_update().filter(pk=deadline.pk, **values).first()
            if current is None:
                continue
            changed = current.calendar_fingerprint != fingerprint
            if changed:
                current.needs_review = True
            current.calendar_fingerprint = fingerprint
            current.last_error = ""
            current.checked_at = timezone.now()
            current.save(update_fields=["calendar_fingerprint", "needs_review", "last_error", "checked_at"])
            event.starts_at = deadline_datetime(result)
            event.save(update_fields=["starts_at"])
