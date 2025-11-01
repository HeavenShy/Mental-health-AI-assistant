import logging
from django.conf import settings
from django.core.mail import send_mail
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from .models import Evaluation

logger = logging.getLogger("chatbot.alerts")

def _target_emails(user):
    # 优先发给用户本人的邮箱；没有就退回到 ALERT_EMAIL
    emails = []
    if getattr(user, "email", None):
        emails.append(user.email)
    fallback = getattr(settings, "ALERT_EMAIL", None)
    if fallback and fallback not in emails:
        emails.append(fallback)
    return emails

@receiver(post_save, sender=Evaluation)
def send_alert_on_high_risk(sender, instance: Evaluation, created: bool, **kwargs):
    try:
        logger.info("signals.post_save(Evaluation): created=%s id=%s risk=%s",
                    created, instance.id, instance.risk)
        if not created:
            return

        risk = (instance.risk or "low").strip().lower()
        if risk != "high":
            logger.info("signals: risk is not high, skip.")
            return

        user = instance.user
        to_addrs = _target_emails(user)
        if not to_addrs:
            logger.warning("signals: no recipients available, skip email. user=%s", user.id)
            return

        subject = "[MH Assistant] HIGH RISK ALERT"
        body = (
            f"User: {user.username}\n"
            f"Risk: HIGH\n"
            f"Time: {timezone.localtime(instance.created_at).strftime('%Y-%m-%d %H:%M')}\n"
            f"Evaluation ID: {instance.id}\n"
            f"Details:\n{(instance.risk_explanation or instance.analysis or '').strip()}\n"
        )

        logger.warning("🚨 HIGH RISK detected (eval=%s user=%s). Sending email to: %s",
                       instance.id, user.id, ", ".join(to_addrs))
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, to_addrs, fail_silently=False)
        logger.info("signals: email sent OK.")
    except Exception as e:
        logger.exception("signals: failed to send alert: %s", e)