import csv
import logging
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config.settings import get_edd_job_settings
from app.storage.blob_store import upload_bytes_to_vercel_blob
from app.shipment_edd.shiprocket import ShiprocketClient
from app.shipment_edd.actions import build_action_link, normalize_awb
from app.database.supabase import SupabaseRestClient


DATE_FIELDS = (
    "edd",
    "expected_delivery_date",
    "estimated_delivery_date",
    "etd",
    "promise_date",
)
DELIVERED_FIELDS = ("delivered_date", "delivery_date", "actual_delivery_date")
RTO_FIELDS = ("rto_initiated_date", "rto_delivered_date", "rto_date")
AWB_FIELDS = ("awb_code", "awb", "awb_number")
MOVEMENT_DATE_FIELDS = (
    "last_movement_date",
    "last_scan_date",
    "last_status_date",
    "status_date",
    "updated_at",
    "updated_on",
    "shipment_track_activities_date",
    "activity_date",
    "scan_date",
    "event_date",
    "pickup_date",
    "shipped_date",
)
CONCERN_STATUS_TERMS = (
    "delay",
    "delayed",
    "exception",
    "hold",
    "held",
    "undelivered",
    "failed",
    "lost",
    "damaged",
    "misroute",
    "misrouted",
)
OPEN_STATUS_TERMS = (
    "manifest",
    "pickup",
    "picked",
    "in transit",
    "transit",
    "shipped",
    "out for delivery",
)
FINAL_STATUS_TERMS = ("delivered", "rto", "return", "cancel")
SKIPPED_MOVEMENT_CONCERN_STATUSES = ("out for pickup", "pickup scheduled")
logger = logging.getLogger(__name__)


def run_shipment_movement_concern_job(
    today=None, dry_run=False, awb_only=False, job_run_id=None
):
    settings = get_edd_job_settings()
    today = today or business_today(settings.timezone)
    logger.info(
        "shipment_movement_concern_job_started dry_run=%s awb_only=%s today=%s timezone=%s "
        "order_window_days=%s shiprocket_token_present=%s "
        "shiprocket_credentials_present=%s supabase_configured=%s report_dir=%s",
        dry_run,
        awb_only,
        today.isoformat(),
        settings.timezone,
        settings.order_window_days,
        bool(settings.shiprocket_token),
        bool(settings.shiprocket_email and settings.shiprocket_password),
        bool(settings.supabase_url and settings.supabase_key),
        settings.report_dir,
    )

    shiprocket = ShiprocketClient(
        token=settings.shiprocket_token,
        email=settings.shiprocket_email,
        password=settings.shiprocket_password,
    )
    supabase = SupabaseRestClient(settings.supabase_url, settings.supabase_key)

    start_date = today - timedelta(days=settings.order_window_days)
    orders = shiprocket.fetch_orders(
        start_date=start_date,
        end_date=today,
        max_pages=settings.max_pages,
        per_page=settings.per_page,
    )
    snapshots = []
    movement_concerns = []

    for order in orders:
        for shipment in iter_shipments(order):
            snapshot = build_snapshot(order, shipment, today)
            if not snapshot.get("awb_code"):
                continue
            snapshots.append(snapshot)

    if supabase.enabled:
        action_rows = supabase.get(
            "shipment_concern_actions",
            {},
            select="awb_code",
        )
        actioned_awbs = {
            normalize_awb(row.get("awb_code"))
            for row in action_rows
            if row.get("awb_code")
        }
        excluded_count = sum(
            1 for snapshot in snapshots
            if normalize_awb(snapshot.get("awb_code")) in actioned_awbs
        )
        if excluded_count:
            logger.info("shipment_movement_concerns_skipped_actioned count=%s", excluded_count)
        snapshots = [
            snapshot for snapshot in snapshots
            if normalize_awb(snapshot.get("awb_code")) not in actioned_awbs
        ]

    tracking_by_awb = shiprocket.fetch_tracking_for_awbs(
        snapshot["awb_code"] for snapshot in snapshots
    )
    for snapshot in snapshots:
        tracking_response = tracking_by_awb.get(snapshot["awb_code"])
        if not isinstance(tracking_response, dict):
            continue
        tracking_data = tracking_response.get("tracking_data")
        if not isinstance(tracking_data, dict):
            continue

        raw_payload = dict(snapshot.get("raw_payload") or {})
        raw_payload["live_tracking_data"] = tracking_data
        snapshot["raw_payload"] = raw_payload
        delayed, updated_edd_date = extract_edd_update(raw_payload)
        snapshot["edd_delayed"] = delayed
        snapshot["updated_edd_date"] = updated_edd_date

    logger.info(
        "shipment_movement_live_tracking_fetched awbs_requested=%s awbs_returned=%s",
        len(snapshots),
        len(tracking_by_awb),
    )

    for snapshot in snapshots:
        concern = build_movement_concern(snapshot, today)
        if concern:
            movement_concerns.append(concern)

    report_concerns = add_action_links(
        movement_concerns,
        None if dry_run else settings.app_base_url,
        None if dry_run else os.getenv("CRON_SECRET"),
    )
    report_csv_path = write_movement_concern_csv(
        report_concerns,
        settings.report_dir,
        today,
    )

    report_blob_url = None
    if not dry_run and report_csv_path and settings.blob_rw_token:
        content = Path(report_csv_path).read_bytes()
        pathname = f"{settings.blob_prefix}/movement-concerns/shipment_movement_concerns_{today.isoformat()}.csv"
        blob = upload_bytes_to_vercel_blob(
            pathname=pathname,
            content=content,
            content_type="text/csv; charset=utf-8",
            access=settings.blob_access,
            token=settings.blob_rw_token,
        )
        report_blob_url = blob.url

    if not dry_run and snapshots:
        supabase.upsert_in_batches(
            "shipment_snapshots",
            snapshots,
            on_conflict="awb_code",
            returning="minimal",
        )
        logger.info("shipment_movement_concern_snapshots_upserted count=%s", len(snapshots))
    elif dry_run:
        logger.info("shipment_movement_concern_persist_skipped reason=dry_run_enabled")

    completed_at = datetime.now(timezone.utc).isoformat()
    run_values = {
        "status": "completed",
        "completed_at": completed_at,
        "orders_fetched": len(orders),
        "shipments_checked": len(snapshots),
        "movement_concerns_found": len(movement_concerns),
        "report_csv_path": str(report_csv_path) if report_csv_path else None,
        "report_blob_url": report_blob_url,
        "awb_codes": [concern["awb_code"] for concern in movement_concerns],
    }
    if job_run_id:
        supabase.update("shipment_movement_concern_job_runs", {"id": f"eq.{job_run_id}"}, run_values)
        if not dry_run and movement_concerns:
            supabase.upsert_in_batches(
                "shipment_movement_concerns",
                [{**concern, "job_run_id": job_run_id, "concern_date": today.isoformat()} for concern in movement_concerns],
                on_conflict="job_run_id,awb_code",
                returning="minimal",
            )

    logger.info(
        "shipment_movement_concern_job_completed orders_fetched=%s "
        "shipments_checked=%s movement_concerns_found=%s",
        len(orders),
        len(snapshots),
        len(movement_concerns),
    )

    awb_codes = [concern["awb_code"] for concern in movement_concerns]
    response = {
        "status": "completed",
        "dry_run": dry_run,
        "orders_fetched": len(orders),
        "shipments_checked": len(snapshots),
        "movement_concerns_found": len(movement_concerns),
        "report_csv_path": str(report_csv_path) if report_csv_path else None,
        "report_blob_url": report_blob_url,
    }
    if awb_only:
        response["awb_codes"] = awb_codes
    else:
        response["movement_concerns"] = report_concerns

    return response


def business_today(timezone_name):
    try:
        tzinfo = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        tzinfo = timezone.utc
    return datetime.now(tzinfo).date()


def iter_shipments(order):
    shipment_lists = []
    for key in ("shipments", "shipment", "shipment_details", "shipments_details"):
        value = order.get(key) if isinstance(order, dict) else None
        if isinstance(value, list):
            shipment_lists.extend(value)
        elif isinstance(value, dict):
            shipment_lists.append(value)

    if shipment_lists:
        for shipment in shipment_lists:
            merged = {**order, **shipment}
            yield merged
    else:
        yield order


def build_snapshot(order, shipment, today):
    awb_code = first_value(shipment, AWB_FIELDS) or first_value(order, AWB_FIELDS)
    edd = parse_date(first_value(shipment, DATE_FIELDS) or first_value(order, DATE_FIELDS))
    delivered_date = parse_date(
        first_value(shipment, DELIVERED_FIELDS) or first_value(order, DELIVERED_FIELDS)
    )
    rto_initiated_date = parse_date(
        first_value(shipment, RTO_FIELDS) or first_value(order, RTO_FIELDS)
    )

    raw_payload = dict(shipment)
    delayed, updated_edd_date = extract_edd_update(raw_payload)

    return {
        "awb_code": clean_value(awb_code),
        "shiprocket_order_id": clean_value(
            order.get("id") or order.get("order_id") or shipment.get("order_id")
        ),
        "channel_order_id": clean_value(
            shipment.get("channel_order_id") or order.get("channel_order_id")
        ),
        "shipment_id": clean_value(
            shipment.get("shipment_id") or shipment.get("id") or order.get("shipment_id")
        ),
        "courier_name": clean_value(
            shipment.get("courier_name")
            or shipment.get("courier_company")
            or order.get("courier_name")
        ),
        "status": clean_value(shipment.get("status") or order.get("status")),
        "edd": edd.isoformat() if edd else None,
        "edd_delayed": delayed,
        "updated_edd_date": updated_edd_date,
        "delivered_date": delivered_date.isoformat() if delivered_date else None,
        "rto_initiated_date": rto_initiated_date.isoformat() if rto_initiated_date else None,
        "last_checked_date": today.isoformat(),
        "raw_payload": raw_payload,
    }


def build_movement_concern(snapshot, today):
    if is_shipment_closed(snapshot):
        return None

    raw_payload = snapshot.get("raw_payload") or {}
    status = snapshot.get("status") or ""
    status_text = normalize_status(status)
    if status_text in SKIPPED_MOVEMENT_CONCERN_STATUSES:
        return None

    live_tracking_data = raw_payload.get("live_tracking_data")
    latest_movement_date = (
        latest_payload_date(live_tracking_data, MOVEMENT_DATE_FIELDS)
        if isinstance(live_tracking_data, dict)
        else None
    )
    if latest_movement_date is None:
        latest_movement_date = latest_payload_date(raw_payload, MOVEMENT_DATE_FIELDS)
    days_since_movement = (
        (today - latest_movement_date).days if latest_movement_date else None
    )
    edd = date.fromisoformat(snapshot["edd"]) if snapshot.get("edd") else None
    days_until_edd = (edd - today).days if edd else None
    reasons = []
    severity = None

    if snapshot.get("edd_delayed"):
        reasons.append("Shiprocket marked the EDD as delayed or updated")
        severity = "high"

    if is_edd_breached(snapshot, today):
        reasons.append("EDD breached and shipment is still open")
        severity = "high"

    if any(term in status_text for term in CONCERN_STATUS_TERMS):
        reasons.append(f"status is concerning: {status}")
        severity = "high"

    if days_since_movement is None:
        if edd and days_until_edd <= 2:
            reasons.append("no movement timestamp found near EDD")
            severity = severity or "medium"
    elif days_since_movement >= 5:
        reasons.append(f"no movement for {days_since_movement} days")
        severity = "high"
    elif days_since_movement >= 3 and edd and days_until_edd <= 2:
        reasons.append(
            f"no movement for {days_since_movement} days with EDD within 2 days"
        )
        severity = severity or "medium"
    elif (
        days_since_movement >= 2
        and edd
        and days_until_edd is not None
        and days_until_edd <= 1
        and any(term in status_text for term in OPEN_STATUS_TERMS)
    ):
        reasons.append(
            f"slow movement near EDD: {days_since_movement} days since last scan"
        )
        severity = severity or "medium"

    if not reasons:
        return None

    return {
        "awb_code": snapshot["awb_code"],
        "severity": severity or "low",
        "reasons": reasons,
        "edd": snapshot.get("edd"),
        "edd_delayed": bool(snapshot.get("edd_delayed")),
        "updated_edd_date": snapshot.get("updated_edd_date"),
        "days_until_edd": days_until_edd,
        "days_since_last_movement": days_since_movement,
        "last_movement_date": latest_movement_date.isoformat()
        if latest_movement_date
        else None,
        "shiprocket_order_id": snapshot.get("shiprocket_order_id"),
        "channel_order_id": snapshot.get("channel_order_id"),
        "shipment_id": snapshot.get("shipment_id"),
        "courier_name": snapshot.get("courier_name"),
        "status": snapshot.get("status"),
    }


def is_edd_breached(snapshot, today):
    if not snapshot.get("edd"):
        return False

    edd = date.fromisoformat(snapshot["edd"])
    return (
        today > edd
        and not snapshot.get("delivered_date")
        and not snapshot.get("rto_initiated_date")
    )


def is_shipment_closed(snapshot):
    if snapshot.get("delivered_date") or snapshot.get("rto_initiated_date"):
        return True

    status = normalize_status(snapshot.get("status"))
    return any(term in status for term in FINAL_STATUS_TERMS)


def normalize_status(status):
    return " ".join(str(status or "").strip().lower().split())


def latest_payload_date(value, matching_keys):
    dates = []
    collect_payload_dates(value, {key.lower() for key in matching_keys}, dates)
    return max(dates) if dates else None


def extract_edd_update(payload):
    """Read Shiprocket's EDD-delay indicators from order/shipment/tracking JSON."""
    delayed_values = []
    updated_dates = []
    collect_edd_update_values(payload, delayed_values, updated_dates)
    delayed = any(parse_bool(value) is True for value in delayed_values)
    updated_edd_date = next(
        (str(value).strip() for value in updated_dates if has_value(value)), None
    )
    return delayed or updated_edd_date is not None, updated_edd_date


def collect_edd_update_values(value, delayed_values, updated_dates):
    if isinstance(value, dict):
        for key, nested_value in value.items():
            normalized_key = str(key).lower()
            if normalized_key in {"delivery_delayed", "is_delayed"}:
                delayed_values.append(nested_value)
            elif normalized_key == "updated_edd_date":
                updated_dates.append(nested_value)
            collect_edd_update_values(nested_value, delayed_values, updated_dates)
    elif isinstance(value, list):
        for item in value:
            collect_edd_update_values(item, delayed_values, updated_dates)


def parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "y"}:
            return True
        if normalized in {"false", "0", "no", "n", ""}:
            return False
    return None


def collect_payload_dates(value, matching_keys, dates, in_tracking_context=False):
    if isinstance(value, dict):
        for key, nested_value in value.items():
            normalized_key = str(key).lower()
            nested_tracking_context = in_tracking_context or any(
                term in normalized_key
                for term in ("track", "activity", "scan", "movement", "history", "event")
            )
            is_named_movement_date = normalized_key in matching_keys or (
                "date" in normalized_key
                and any(term in normalized_key for term in ("scan", "status", "activity"))
            )
            is_tracking_event_timestamp = in_tracking_context and normalized_key in {
                "date",
                "time",
                "datetime",
                "timestamp",
            }
            if is_named_movement_date or is_tracking_event_timestamp:
                parsed_date = parse_date(nested_value)
                if parsed_date:
                    dates.append(parsed_date)
            collect_payload_dates(
                nested_value,
                matching_keys,
                dates,
                in_tracking_context=nested_tracking_context,
            )
    elif isinstance(value, list):
        for item in value:
            collect_payload_dates(
                item,
                matching_keys,
                dates,
                in_tracking_context=in_tracking_context,
            )


def write_movement_concern_csv(movement_concerns, report_dir, today):
    path = Path(report_dir)
    path.mkdir(parents=True, exist_ok=True)
    report_path = path / f"shipment_movement_concerns_{today.isoformat()}.csv"

    fieldnames = [
        "awb_code",
        "severity",
        "reasons",
        "EDD",
        "edd_delayed",
        "updated_edd_date",
        "Send Mail and Mark as Done",
        "Mark Manual Resolve",
        "days_until_edd",
        "days_since_last_movement",
        "last_movement_date",
        "shiprocket_order_id",
        "channel_order_id",
        "shipment_id",
        "courier_name",
        "status",
    ]
    with report_path.open("w", newline="", encoding="utf-8") as report:
        writer = csv.DictWriter(report, fieldnames=fieldnames)
        writer.writeheader()
        for concern in movement_concerns:
            row = {
                key: concern.get("edd") if key == "EDD" else concern.get(key)
                for key in fieldnames
            }
            row["Send Mail and Mark as Done"] = concern.get("send_mail_and_mark_done")
            row["Mark Manual Resolve"] = concern.get("mark_manual_resolve")
            row["reasons"] = "; ".join(concern.get("reasons") or [])
            writer.writerow(row)

    return report_path


def add_action_links(movement_concerns, app_base_url, action_secret):
    if movement_concerns and not (app_base_url and action_secret):
        logger.warning(
            "shipment_concern_action_links_unavailable app_base_url_present=%s "
            "cron_secret_present=%s",
            bool(app_base_url),
            bool(action_secret),
        )
    linked_concerns = []
    for concern in movement_concerns:
        linked_concern = dict(concern)
        linked_concern["send_mail_and_mark_done"] = build_action_link(
            app_base_url,
            concern.get("awb_code"),
            "email_escalation",
            action_secret,
        )
        linked_concern["mark_manual_resolve"] = build_action_link(
            app_base_url,
            concern.get("awb_code"),
            "manual_resolve",
            action_secret,
        )
        linked_concerns.append(linked_concern)
    return linked_concerns


def first_value(mapping, keys):
    if not isinstance(mapping, dict):
        return None

    for key in keys:
        value = mapping.get(key)
        if has_value(value):
            return value
    return None


def has_value(value):
    return value not in (None, "", "0000-00-00", "0000-00-00 00:00:00", "null")


def clean_value(value):
    if not has_value(value):
        return None
    return str(value)


def parse_date(value):
    if not has_value(value):
        return None

    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    text = str(value).strip()
    if not text:
        return None

    for fmt in (
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%b %d, %Y",
        "%d %b %Y",
    ):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None
