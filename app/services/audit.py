from app.extensions import db
from app.models import AuditLog


def serializable(values: dict | None) -> dict | None:
    if values is None:
        return None
    return {key: value if isinstance(value, (int, bool)) else str(value) for key, value in values.items()}


def record(
    actor: str,
    action: str,
    entity: str,
    entity_id: int,
    reason: str,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    db.session.add(
        AuditLog(
            actor=actor,
            action=action,
            entity=entity,
            entity_id=entity_id,
            before=serializable(before),
            after=serializable(after),
            reason=reason,
        )
    )
