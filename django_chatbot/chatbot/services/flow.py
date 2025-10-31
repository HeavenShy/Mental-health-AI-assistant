import re, random, datetime
from django.core.mail import send_mail
from django.conf import settings
import logging

TRIGGERS = ("i want to buy medicine", "buy medicine", "purchase medicine", "order medicine")

ALLOWED_PAYS = {
    "bank": "card",
    "cash on delivery": "cod",
}
PAY_HINT = "Available payment methods: Bank card / Cash on delivery."

PHONE_RE = re.compile(r"^(\+?\d[\d -]{6,}\d)$")  # At least 8 digits

logger = logging.getLogger(__name__)

def want_to_buy_drug(msg: str) -> bool:
    m = (msg or "").strip().lower()
    return any(t in m for t in TRIGGERS)

def is_valid_phone(p: str) -> bool:
    if not p: return False
    return bool(PHONE_RE.match(p.strip()))

def is_valid_address(addr: str) -> bool:
    return bool(addr and len(addr.strip()) >= 6)

def normalize_pay(pay_text: str) -> str:
    if not pay_text: return ""
    t = pay_text.strip().lower()
    for key, code in ALLOWED_PAYS.items():
        if key in t:
            return code
    if t in ALLOWED_PAYS.values():
        return t
    return ""

def generate_order_no() -> str:
    ts = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    rnd = random.randint(100000, 999999)
    return f"{ts}-{rnd}"

def pay_display(code: str) -> str:
    for name, c in ALLOWED_PAYS.items():
        if c == code:
            return name.title()
    return code or "Unknown"

def send_order_email(to_email: str, order_no: str, drug: str, address: str, pay: str, phone: str) -> None:
    subject = f"Your order has been created: {order_no}"
    body = (
        f"Order No: {order_no}\n"
        f"Drug name: {drug}\n"
        f"Shipping address: {address}\n"
        f"Payment method: {pay}\n"
        f"Phone: {phone}\n\n"
        "Thank you for using our medication ordering service.Please use medication as directed by your doctor."
    )
    try:
        send_mail(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,
            [to_email],
            fail_silently=False,
        )
        logger.info("Order email sent: %s -> %s", order_no, to_email)
    except Exception as e:
        logger.exception("Failed to send order email: %s -> %s", order_no, to_email)
        raise
