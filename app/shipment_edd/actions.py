import hashlib
import hmac
import time
from urllib.parse import urlencode


ACTION_LINK_TTL_SECONDS = 30 * 24 * 60 * 60
ACTION_PATHS = {
    "email_escalation": "/api/shipments/movement-concerns/actions/send-mail-and-mark-done",
    "manual_resolve": "/api/shipments/movement-concerns/actions/mark-manual-resolve",
}


def build_action_link(base_url, awb_code, action_type, secret, now=None):
    if not base_url or not secret or action_type not in ACTION_PATHS:
        return None
    awb_code = normalize_awb(awb_code)
    expires = int(now if now is not None else time.time()) + ACTION_LINK_TTL_SECONDS
    signature = sign_action(awb_code, action_type, expires, secret)
    query = urlencode({"awb": awb_code, "expires": expires, "sig": signature})
    return f"{base_url.rstrip('/')}{ACTION_PATHS[action_type]}?{query}"


def verify_action_link(awb_code, action_type, expires, signature, secret, now=None):
    if not secret or action_type not in ACTION_PATHS:
        return False
    try:
        expires = int(expires)
    except (TypeError, ValueError):
        return False
    current_time = int(now if now is not None else time.time())
    if expires < current_time or expires > current_time + ACTION_LINK_TTL_SECONDS:
        return False
    expected = sign_action(normalize_awb(awb_code), action_type, expires, secret)
    return hmac.compare_digest(str(signature or ""), expected)


def sign_action(awb_code, action_type, expires, secret):
    message = f"{action_type}:{normalize_awb(awb_code)}:{int(expires)}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def normalize_awb(awb_code):
    return str(awb_code or "").strip().upper()


def valid_awb(awb_code):
    value = normalize_awb(awb_code)
    return 5 <= len(value) <= 32 and value.replace("-", "").isalnum()
