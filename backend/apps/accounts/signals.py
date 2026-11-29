from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver


def _ip(request):
    if request is None:
        return None
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    return (fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR"))


@receiver(user_logged_in)
def on_login(sender, request, user, **kw):
    from apps.documents.models import AuditLog
    AuditLog.objects.create(actor=user, action="auth:login", ip=_ip(request))


@receiver(user_logged_out)
def on_logout(sender, request, user, **kw):
    from apps.documents.models import AuditLog
    if user:
        AuditLog.objects.create(actor=user, action="auth:logout", ip=_ip(request))


@receiver(user_login_failed)
def on_failed(sender, credentials, request=None, **kw):
    from apps.documents.models import AuditLog
    AuditLog.objects.create(action="auth:login_failed", actor_label=str(credentials.get("username", ""))[:150], ip=_ip(request))
