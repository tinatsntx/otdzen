from datetime import datetime

from packages.core.enums import ActorType
from packages.db.models import AuditEvent
from services.api.audit import serialize_audit_event
from services.api.operator_accounts import parse_operator_users_env, verify_operator_password_hash


KNOWN_PASSWORD = "otdzen-meridian-cobalt-forge-518"
KNOWN_HASH = (
    "pbkdf2_sha256$600000$2a580841caec03f2b4c0ede0e87c8eaf$"
    "b51ccaab175a70a5e01b92e7a58770d99b5c353c146190d128b1d42711ceeffa"
)


def test_parse_operator_users_env_normalizes_records(monkeypatch):
    monkeypatch.setenv(
        "OTDZEN_OPERATOR_USERS_JSON",
        """
        [
          {
            "email": " Operator@OTDZEN.app ",
            "name": "OTDZEN Operator",
            "role": "admin",
            "password_hash": "example-hash",
            "active": true
          }
        ]
        """,
    )

    parsed = parse_operator_users_env()

    assert parsed == [
        {
            "email": "operator@otdzen.app",
            "name": "OTDZEN Operator",
            "role": "admin",
            "password_hash": "example-hash",
            "active": True,
        }
    ]


def test_verify_operator_password_hash_accepts_known_password():
    assert verify_operator_password_hash(KNOWN_PASSWORD, KNOWN_HASH) is True
    assert verify_operator_password_hash("wrong-password", KNOWN_HASH) is False


def test_serialize_audit_event_uses_actor_name_and_iso_timestamp():
    event = AuditEvent(
        id=42,
        actor_type=ActorType.OPERATOR,
        actor_id="operator@otdzen.app",
        event_type="approval_gate.resolved",
        entity_type="approval_gate",
        entity_id="9",
        payload_json={"actor_name": "OTDZEN Operator", "action": "approve"},
        created_at=datetime(2026, 3, 16, 12, 30, 45),
    )

    serialized = serialize_audit_event(event)

    assert serialized["actor_label"] == "OTDZEN Operator"
    assert serialized["actor_type"] == "operator"
    assert serialized["created_at"] == "2026-03-16T12:30:45"
