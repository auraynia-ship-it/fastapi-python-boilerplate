import base64
import json
import logging
import threading
import time
from datetime import date, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


SHIPROCKET_BASE_URL = "https://apiv2.shiprocket.in/v1/external"
SHIPROCKET_LOGIN_URL = f"{SHIPROCKET_BASE_URL}/auth/login"
SHIPROCKET_ORDERS_URL = f"{SHIPROCKET_BASE_URL}/orders"
SHIPROCKET_TRACK_AWBS_URL = f"{SHIPROCKET_BASE_URL}/courier/track/awbs"
SHIPROCKET_SERVICEABILITY_URL = f"{SHIPROCKET_BASE_URL}/courier/serviceability/"
logger = logging.getLogger(__name__)
TOKEN_CACHE_TTL_SECONDS = 9 * 24 * 60 * 60
TOKEN_EXPIRY_BUFFER_SECONDS = 5 * 60
_TOKEN_CACHE = {}
_TOKEN_CACHE_LOCK = threading.RLock()


class ShiprocketError(RuntimeError):
    pass


class ShiprocketClient:
    def __init__(self, token=None, email=None, password=None, timeout=30):
        self.email = email
        self.password = password
        self.timeout = timeout
        cached_token = get_cached_token(email) if email and password else None
        self.token = cached_token or token

    def refresh_token(self):
        if not self.email or not self.password:
            logger.warning(
                "shiprocket_token_refresh_skipped email_present=%s password_present=%s",
                bool(self.email),
                bool(self.password),
            )
            raise ShiprocketError(
                "Set SHIPROCKET_TOKEN, or set both SHIPROCKET_EMAIL and "
                "SHIPROCKET_PASSWORD so the job can refresh a Shiprocket token."
            )

        with _TOKEN_CACHE_LOCK:
            cached_token = get_cached_token(self.email)
            if cached_token:
                self.token = cached_token
                logger.info("shiprocket_token_cache_hit")
                return cached_token

            logger.info("shiprocket_token_refresh_started email_present=%s", bool(self.email))
            response_data = self._request(
                SHIPROCKET_LOGIN_URL,
                method="POST",
                payload={"email": self.email, "password": self.password},
                include_auth=False,
                retry_on_unauthorized=False,
            )
            token = response_data.get("token")
            if not token:
                raise ShiprocketError("Shiprocket login response did not include a token.")

            self.token = token
            cache_token(self.email, token)
            logger.info(
                "shiprocket_token_refresh_completed cache_ttl_seconds=%s",
                token_cache_ttl(token),
            )
            return token

    def fetch_orders(self, start_date=None, end_date=None, max_pages=20, per_page=100):
        orders = []
        start_date = start_date or (date.today() - timedelta(days=45))
        end_date = end_date or date.today()
        page = 1

        while max_pages is None or page <= max_pages:
            params = {
                "page": page,
                "per_page": per_page,
                "from": start_date.isoformat(),
                "to": end_date.isoformat(),
            }
            response = self._request(f"{SHIPROCKET_ORDERS_URL}?{urlencode(params)}")
            page_orders = extract_orders(response)
            logger.info(
                "shiprocket_orders_page_fetched page=%s count=%s",
                page,
                len(page_orders),
            )
            orders.extend(page_orders)

            if not page_orders or len(page_orders) < per_page:
                break

            page += 1

        return orders

    def fetch_serviceability(self, pickup_postcode, delivery_postcode, weight, cod, mode=None):
        params = {
            "pickup_postcode": pickup_postcode,
            "delivery_postcode": delivery_postcode,
            "weight": weight,
            "cod": cod,
        }
        if mode:
            params["mode"] = mode
        return self._request(f"{SHIPROCKET_SERVICEABILITY_URL}?{urlencode(params)}")

    def fetch_tracking_for_awbs(self, awb_codes, batch_size=50):
        tracking_by_awb = {}
        normalized_awbs = list(dict.fromkeys(str(awb).strip() for awb in awb_codes if awb))

        for start in range(0, len(normalized_awbs), batch_size):
            batch = normalized_awbs[start : start + batch_size]
            response = self._request(
                SHIPROCKET_TRACK_AWBS_URL,
                method="POST",
                payload={"awbs": batch},
            )
            if isinstance(response, dict):
                tracking_by_awb.update(response)

        return tracking_by_awb

    def _request(
        self,
        url,
        method="GET",
        payload=None,
        include_auth=True,
        retry_on_unauthorized=True,
    ):
        headers = {"Content-Type": "application/json"}
        body = None
        if include_auth:
            if not self.token:
                self.refresh_token()
            headers["Authorization"] = f"Bearer {self.token}"

        if payload is not None:
            body = json.dumps(payload).encode("utf-8")

        request = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code == 401 and include_auth and retry_on_unauthorized:
                logger.warning("shiprocket_request_unauthorized_refreshing url=%s", url)
                invalidate_cached_token(self.email, self.token)
                self.token = None
                self.refresh_token()
                return self._request(
                    url,
                    method=method,
                    payload=payload,
                    include_auth=include_auth,
                    retry_on_unauthorized=False,
                )

            detail = error.read().decode("utf-8") if error.fp else error.reason
            logger.warning(
                "shiprocket_request_failed status_code=%s url=%s detail=%s",
                error.code,
                url,
                detail,
            )
            raise ShiprocketError(f"Shiprocket API error {error.code}: {detail}") from error
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            logger.warning("shiprocket_request_error url=%s error=%s", url, error)
            raise ShiprocketError(f"Unable to call Shiprocket API: {error}") from error


def get_cached_token(email):
    if not email:
        return None
    with _TOKEN_CACHE_LOCK:
        key = email.strip().lower()
        entry = _TOKEN_CACHE.get(key)
        if not entry:
            return None
        token, expires_at = entry
        if expires_at <= time.time():
            _TOKEN_CACHE.pop(key, None)
            return None
        return token


def cache_token(email, token):
    if email:
        with _TOKEN_CACHE_LOCK:
            _TOKEN_CACHE[email.strip().lower()] = (
                token,
                time.time() + token_cache_ttl(token),
            )


def invalidate_cached_token(email, token=None):
    if not email:
        return
    with _TOKEN_CACHE_LOCK:
        key = email.strip().lower()
        cached = _TOKEN_CACHE.get(key)
        if cached and (token is None or cached[0] == token):
            _TOKEN_CACHE.pop(key, None)


def token_cache_ttl(token):
    expires_at = jwt_expiration(token)
    if expires_at is None:
        return TOKEN_CACHE_TTL_SECONDS
    remaining = expires_at - time.time() - TOKEN_EXPIRY_BUFFER_SECONDS
    return max(0, min(TOKEN_CACHE_TTL_SECONDS, int(remaining)))


def jwt_expiration(token):
    try:
        payload_segment = token.split(".")[1]
        payload_segment += "=" * (-len(payload_segment) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_segment).decode("utf-8"))
        expires_at = payload.get("exp")
        return float(expires_at) if expires_at is not None else None
    except (IndexError, ValueError, TypeError, json.JSONDecodeError):
        return None


def extract_orders(response):
    if isinstance(response, list):
        return response

    if not isinstance(response, dict):
        return []

    data = response.get("data")
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in ("data", "orders", "results", "records"):
            value = data.get(key)
            if isinstance(value, list):
                return value

    for key in ("orders", "results", "records"):
        value = response.get(key)
        if isinstance(value, list):
            return value

    return []
