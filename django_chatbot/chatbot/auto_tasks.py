from celery import shared_task
from celery import shared_task, current_app as celery_app
from django.contrib.auth import get_user_model
from django.utils import timezone
from .models import Chat, Evaluation
from .service import analyze_conversations
import logging
from django.conf import settings
from kombu.exceptions import OperationalError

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
        ok = bool(replies)
        if not ok:
            logger.info("celery ping: no workers responding")
        return ok
    except OperationalError as e:
        logger.info("celery unavailable (broker): %s", e)
        return False
    except Exception as e:
        logger.info("celery unavailable (other): %s", e)
        return False

def _sync_evaluate(user, limit=20, min_required=1):
    chats = _collect_recent_chats(user, limit=limit, only_after_last_eval=False)[0] \
            if isinstance(_collect_recent_chats(user, limit=limit, only_after_last_eval=False), tuple) \
            else _collect_recent_chats(user, limit=limit, only_after_last_eval=False)

    if len(chats) < min_required:
        logger.info("sync auto-eval skipped: not enough chats (<%d)", min_required)
        return None

    try:
        result = analyze_conversations(chats) or {}
    except Exception as e:
        logger.exception("sync auto-eval analyze failed: %s", e)
        return None

    risk = (result.get("risk") or "low").strip().lower()
    if risk not in ("high", "low"):
        risk = "low"

    evaluation = Evaluation.objects.create(
        user=user,
        analysis=result.get("analysis", ""),
        risk=risk,
        risk_explanation=result.get("risk_explanation", ""),
        created_at=timezone.now(),
    )
    logger.info("sync auto-eval OK: user=%s eval_id=%s risk=%s", user.id, evaluation.id, risk)
    return {"evaluation_id": evaluation.id, "risk": risk}

def trigger_auto_eval(user, limit=20, min_required=1):
    if celery_available():
        logger.info("auto-eval MODE=ASYNC (Celery)")
        res = run_evaluation_for_user.delay(user.id, limit=limit, min_required=min_required)
        if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
            try:
                eager_result = res.get(timeout=15)
                logger.info("eager auto-eval result: %s", eager_result)
                return eager_result
            except Exception as e:
                logger.exception("eager get() failed: %s", e)
                return None
        return None
    else:
        logger.info("auto-eval MODE=SYNC (fallback)")
        return _sync_evaluate(user, limit=limit, min_required=min_required)

@shared_task(bind=True, rate_limit="6/m")
def run_evaluation_for_user(self, user_id, limit=20, min_required=1):
    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return None

    chats = _collect_recent_chats(user, limit=limit, only_after_last_eval=True)
    if len(chats) < min_required:
        return None

    result = analyze_conversations(chats) or {}
    evaluation = Evaluation.objects.create(
        user=user,
        analysis=result.get("analysis", ""),
        risk=result.get("risk", "low"),
        risk_explanation=result.get("risk_explanation", ""),
        created_at=timezone.now(),
    )
    logger.info("auto-eval OK: user=%s eval_id=%s risk=%s", user.id, evaluation.id, evaluation.risk)
    return {"evaluation_id": evaluation.id, "risk": evaluation.risk}