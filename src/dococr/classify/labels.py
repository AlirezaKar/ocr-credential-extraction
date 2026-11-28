"""Enumerations + Persian display names."""
from __future__ import annotations
from enum import StrEnum


class DocumentType(StrEnum):
    NATIONAL_ID = "national_id"
    VEHICLE_REGISTRATION_CARD = "vehicle_registration_card"
    PASSPORT = "passport"
    MILITARY_SERVICE_CARD = "military_service_card"
    VEHICLE_TITLE_DEED = "vehicle_title_deed"
    BIRTH_CERTIFICATE = "birth_certificate"
    DRIVING_LICENSE = "driving_license"


class Design(StrEnum):
    OLD = "old"
    NEW = "new"


class Face(StrEnum):
    FRONT = "front"
    BACK = "back"


TYPE_FA = {
    "national_id": "کارت ملی",
    "vehicle_registration_card": "کارت ماشین",
    "passport": "پاسپورت",
    "military_service_card": "کارت پایان خدمت",
    "vehicle_title_deed": "سند ماشین",
    "birth_certificate": "شناسنامه",
    "driving_license": "گواهینامه رانندگی",
}
