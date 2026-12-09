from django.core.paginator import Paginator
from django.db.models import Q

from apps.accounts.permissions import allowed, screen
from apps.management.models import AuditEvent


@allowed("ADMINISTRADOR")
def admin_audit(request):
    action = request.GET.get("action", "").strip()
    query = request.GET.get("q", "").strip()[:100]
    valid_actions = dict(AuditEvent.ACTIONS)

    events = AuditEvent.objects.select_related("actor")
    if action in valid_actions:
        events = events.filter(action=action)
    else:
        action = ""
    if query:
        events = events.filter(
            Q(summary__icontains=query)
            | Q(object_label__icontains=query)
            | Q(object_id__icontains=query)
            | Q(actor_name__icontains=query)
        )

    page = Paginator(events, 40).get_page(request.GET.get("page"))
    return screen(
        request,
        "management/auditoria.html",
        page=page,
        actions=AuditEvent.ACTIONS,
        selected_action=action,
        query=query,
        total_events=page.paginator.count,
    )
