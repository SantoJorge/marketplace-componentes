from apps.accounts.permissions import role
from apps.management.models import AuditEvent


def record_admin_action(
    request,
    *,
    action,
    object_type,
    object_id="",
    object_label="",
    summary,
    before=None,
    after=None,
):
    """Guarda un resumen sin contraseñas, correos ni datos de pago."""
    details = {}
    if before is not None:
        details["antes"] = before
    if after is not None:
        details["despues"] = after

    actor = request.user
    return AuditEvent.objects.create(
        actor=actor if actor.is_authenticated else None,
        actor_name=(actor.get_username() if actor.is_authenticated else "Sistema"),
        actor_role=(role(actor) if actor.is_authenticated else "SISTEMA"),
        action=action,
        object_type=object_type,
        object_id=str(object_id or ""),
        object_label=(object_label or "")[:200],
        summary=summary[:255],
        details=details,
    )
