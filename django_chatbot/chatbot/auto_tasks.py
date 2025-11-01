from celery import shared_task, current_app as celery_app
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.conf import settings
from django.core.mail import send_mail
from kombu.exceptions import OperationalError
import logging
from .models import Chat, Evaluation
from .service import analyze_conversations

logger = logging.getLogger("chatbot.auto_tasks")
User = get_user_model()

def _collect_recent_chats(user, limit=20, only_after_last_eval=True):
    qs = Chat.objects.filter(user=user)
    if only_after_last_eval:
        last_eval = Evaluation.objects.filter(user=user).order_by("-created_at").first()
        if last_eval:
            qs = qs.filter(created_at__gt=last_eval.created_at)
    chats = list(qs.order_by("-created_at")[:limit])
    chats.reverse()
    return chats

def celery_available(timeout: float = 0.4) -> bool:
    try:
        with celery_app.connection_or_acquire() as conn:
            conn.ensure_connection(max_retries=1)
        replies = celery_app.control.ping(timeout=timeout)
        return bool(replies)
    except Exception:
        return False

def _normalize_risk(val: str) -> str:
    v = (val or "low").strip().lower()
    return v if v in ("high", "low") else "low"

def _sync_evaluate(user, limit=20, min_required=1):
    chats = _collect_recent_chats(user, limit=limit, only_after_last_eval=False)
    if len(chats) < min_required:
        return {}
    try:
        result = analyze_conversations(chats) or {}
    except Exception:
        return {}
    risk = _normalize_risk(result.get("risk"))
    evaluation = Evaluation.objects.create(
        user=user,
        analysis=result.get("analysis", ""),
        risk=risk,
        risk_explanation=result.get("risk_explanation", ""),
        score=result.get("score"),
        created_at=timezone.now(),
    )
    logger.info("sync auto-eval OK: user=%s eval_id=%s risk=%s score=%s", user.id, evaluation.id, risk, evaluation.score)
    return {"evaluation_id": evaluation.id, "risk": risk}

def trigger_auto_eval(user, limit=20, min_required=1):
    if celery_available():
        res = run_evaluation_for_user.delay(user.id, limit=limit, min_required=min_required)
        if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
            try:
                eager_result = res.get(timeout=15) or {}
                return eager_result
            except Exception:
                return {}
        return {}
    else:
        return _sync_evaluate(user, limit=limit, min_required=min_required)

@shared_task(bind=True, rate_limit="6/m")
def run_evaluation_for_user(self, user_id, limit=20, min_required=1):
    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return {}
    chats = _collect_recent_chats(user, limit=limit, only_after_last_eval=True)
    if len(chats) < min_required:
        return {}
    try:
        result = analyze_conversations(chats) or {}
    except Exception:
        return {}
    risk = _normalize_risk(result.get("risk"))
    evaluation = Evaluation.objects.create(
        user=user,
        analysis=result.get("analysis", ""),
        risk=risk,
        risk_explanation=result.get("risk_explanation", ""),
        score=result.get("score"),
        created_at=timezone.now(),
    )
    logger.info("async auto-eval OK: user=%s eval_id=%s risk=%s score=%s", user.id, evaluation.id, risk, evaluation.score)
    try:
        if risk == "high":
            to_addrs = []
            if getattr(user, "email", None):
                to_addrs.append(user.email)
            fallback = getattr(settings, "ALERT_EMAIL", None)
            if fallback and fallback not in to_addrs:
                to_addrs.append(fallback)

            if to_addrs:
                subject = "[MH Assistant] HIGH RISK ALERT (Celery)"

                ts = timezone.localtime(evaluation.created_at).strftime("%Y-%m-%d %H:%M")
                detail = (evaluation.risk_explanation or evaluation.analysis or "").strip()
                body = (
                    f"User: {user.username}\n"
                    f"Risk: HIGH\n"
                    f"Time: {ts}\n"
                    f"Evaluation ID: {evaluation.id}\n"
                    f"Details:\n{detail}\n"
                )

                logger.warning(
                    "🚨 [Celery] HIGH RISK detected (eval=%s user=%s). Email to: %s",
                    evaluation.id, user.id, ", ".join(to_addrs)
                )
                send_mail(
                    subject,
                    body,
                    settings.DEFAULT_FROM_EMAIL,
                    to_addrs,
                    fail_silently=False,
                )
                logger.info("[Celery] high-risk alert email sent.")
            else:
                logger.warning("[Celery] HIGH risk but no recipient email.")
    except Exception as e:
        logger.exception("[Celery] alert send failed: %s", e)
    return {"evaluation_id": evaluation.id, "risk": risk}