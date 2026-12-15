"""Loading and validation of the approved MSP business data."""

from __future__ import annotations

import json
from typing import Any

from backend.config import PROJECT_ROOT, ConfigurationError, load_json


class KnowledgeDataError(ConfigurationError):
    """Raised when business data does not match the approved schema."""


def load_business_data() -> tuple[dict[str, Any], dict[str, Any]]:
    services = load_json("data/services.json")
    business = load_json("data/business_info.json")
    _validate_services(services)
    _validate_business(business)
    return services, business


def load_system_prompt() -> str:
    prompt_path = PROJECT_ROOT / "data" / "system_prompt.md"
    try:
        prompt = prompt_path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise KnowledgeDataError("Cannot read system_prompt.md.") from exc
    if not prompt:
        raise KnowledgeDataError("system_prompt.md must not be empty.")
    return prompt


def build_system_message(
    prompt: str,
    services: dict[str, Any],
    business: dict[str, Any],
) -> dict[str, str]:
    contacts = business["contacts"]
    business_context = {
        "name": business["name"],
        "purpose": business["purpose"],
        "is_demo": business["is_demo"],
        "schedule": business["schedule"],
        "contacts": {
            "has_active_channels": contacts["has_active_channels"],
            "address": contacts["address"],
            "email": contacts["email"],
        },
    }
    knowledge_context = {
        "business": business_context,
        "services": services,
    }
    serialized_context = json.dumps(
        knowledge_context,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    content = (
        f"{prompt.strip()}\n\n"
        "Утверждённые бизнес-данные в JSON. Используй их как единственный источник фактов:\n"
        f"{serialized_context}"
    )
    return {"role": "system", "content": content}


def _validate_services(data: Any) -> None:
    if not isinstance(data, dict):
        raise KnowledgeDataError("services.json must contain a JSON object.")

    categories = data.get("categories")
    services = data.get("services")
    if not isinstance(categories, list) or not isinstance(services, list):
        raise KnowledgeDataError("services.json must define categories and services arrays.")

    category_ids: set[str] = set()
    for category in categories:
        if (
            not isinstance(category, dict)
            or not isinstance(category.get("id"), str)
            or not isinstance(category.get("name"), str)
            or not category["name"].strip()
        ):
            raise KnowledgeDataError("Each category must have a string ID and name.")
        category_ids.add(category["id"])
    if len(category_ids) != 4 or len(categories) != 4:
        raise KnowledgeDataError("services.json must define four unique categories.")
    if len(services) != 12:
        raise KnowledgeDataError("services.json must define exactly twelve services.")

    service_ids: set[str] = set()
    category_counts = {category_id: 0 for category_id in category_ids}
    for service in services:
        if not isinstance(service, dict):
            raise KnowledgeDataError("Each service must be a JSON object.")

        service_id = service.get("id")
        category_id = service.get("category_id")
        price = service.get("price_rub")
        if not isinstance(service_id, str) or service_id in service_ids:
            raise KnowledgeDataError("Service IDs must be unique strings.")
        if category_id not in category_counts:
            raise KnowledgeDataError(f"Service {service_id} has an unknown category.")
        if not isinstance(price, int) or isinstance(price, bool) or price <= 0:
            raise KnowledgeDataError(f"Service {service_id} has an invalid price.")
        if (
            service.get("currency") != "RUB"
            or service.get("price_type") != "from"
            or service.get("is_demo") is not True
        ):
            raise KnowledgeDataError(f"Service {service_id} is missing approved demo labels.")
        if not all(
            isinstance(service.get(field), str)
            for field in ("name", "description")
        ):
            raise KnowledgeDataError(f"Service {service_id} is missing text fields.")

        service_ids.add(service_id)
        category_counts[category_id] += 1

    if set(category_counts.values()) != {3}:
        raise KnowledgeDataError("Each service category must contain exactly three services.")


def _validate_business(data: Any) -> None:
    if not isinstance(data, dict) or data.get("is_demo") is not True:
        raise KnowledgeDataError("business_info.json must identify the business as demo data.")

    schedule = data.get("schedule")
    if not isinstance(schedule, dict) or schedule != {
        "every_day": True,
        "opens_at": "09:00",
        "closes_at": "20:00",
    }:
        raise KnowledgeDataError("business_info.json has an invalid approved schedule.")

    contacts = data.get("contacts")
    if not isinstance(contacts, dict) or contacts.get("has_active_channels") is not False:
        raise KnowledgeDataError("business_info.json must state that active channels are absent.")

    if not isinstance(data.get("name"), str) or not data["name"].strip():
        raise KnowledgeDataError("business_info.json must define the business name.")

    for field in ("address", "email"):
        contact = contacts.get(field)
        if (
            not isinstance(contact, dict)
            or not isinstance(contact.get("value"), str)
            or not contact["value"].strip()
            or contact.get("is_demo") is not True
            or contact.get("label") != "DEMO"
        ):
            raise KnowledgeDataError(f"The {field} must be marked DEMO.")

    phone = contacts.get("phone")
    if (
        not isinstance(phone, dict)
        or not isinstance(phone.get("value"), str)
        or not phone["value"].strip()
        or phone.get("is_demo") is not True
        or phone.get("display_only") is not True
        or phone.get("expose_to_assistant") is not False
    ):
        raise KnowledgeDataError("The phone placeholder must be display-only and hidden from the assistant.")
