"""Email notifications for shipment status summary jobs."""

import json
import re
import logging
import smtplib
from html import escape
from email.message import EmailMessage


logger = logging.getLogger(__name__)


def _human_label(value):
    custom = {
        "send_mail_and_mark_done": "Send Mail and Mark as Done",
        "mark_manual_resolve": "Mark Manual Resolve",
    }
    if str(value) in custom:
        return custom[str(value)]
    special = {
        "awb": "AWB", "cod": "COD", "csv": "CSV", "edd": "EDD",
        "id": "ID", "pdf": "PDF", "rto": "RTO", "sku": "SKU", "url": "URL",
    }
    return " ".join(
        special.get(word.casefold(), word.capitalize())
        for word in str(value).replace("_", " ").split()
    )


def _render_cell(value):
    text = str(value)
    if text.startswith(("https://", "http://")):
        return f'<a href="{escape(text, quote=True)}" style="color:#2563eb">{escape(text)}</a>'
    return escape(text)


def _render_job_cell(column, value):
    if value is None:
        return "-"
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, default=str)
    if column == "send_mail_and_mark_done" and str(value).startswith("https://"):
        return (
            f'<a href="{escape(str(value), quote=True)}" style="color:#2563eb">'
            "Send Mail and Mark as Done</a>"
        )
    if column == "mark_manual_resolve" and str(value).startswith("https://"):
        return (
            f'<a href="{escape(str(value), quote=True)}" style="color:#2563eb">'
            "Mark Manual Resolve</a>"
        )
    return _render_cell(value)


def _render_table(title, values):
    if not values:
        return ""
    rows = "".join(
        "<tr>"
        f'<td style="padding:8px 12px;border-bottom:1px solid #e5e7eb">{escape(_human_label(key))}</td>'
        f'<td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;text-align:right">{_render_cell(value)}</td>'
        "</tr>"
        for key, value in values.items()
    )
    return (
        '<h2 style="font-size:16px;margin:24px 0 8px">'
        f"{escape(_human_label(title))}</h2>"
        '<table role="presentation" style="width:100%;border-collapse:collapse;'
        'background:#fff;border:1px solid #e5e7eb">'
        f"{rows}</table>"
    )


def _summary_email_bodies(job_id, result):
    status_keywords = result.get("status_keywords") or {}
    sku_summaries = result.get("sku_summaries") or []

    text_body = (
        "Shipment Status Summary\n"
        f"Date range: {result.get('from')} to {result.get('to')}\n"
        f"Fetched orders: {result.get('fetched_orders', 0)}\n"
        f"Job ID: {job_id}\n"
    )
    sku_sections = []
    for sku_summary in sku_summaries:
        packets = sku_summary.get("packets") or {}
        rto_statuses = sku_summary.get("rto_statuses") or {}
        ignored_statuses = sku_summary.get("ignored_statuses") or {}
        name = sku_summary.get("name") or "Unnamed SKU"
        rto_rate = sku_summary.get("rto_rate_percent")
        rto_rate_display = f"{rto_rate:.2f}%" if rto_rate is not None else "N/A"
        sku_ids = sku_summary.get("sku_ids") or []
        text_body += (
            f"\n{name}\n"
            f"SKU IDs: {', '.join(str(value) for value in sku_ids)}\n"
            f"Matched packets: {sku_summary.get('matched_packets', 0)}\n"
            f"Ignored packets: {sku_summary.get('ignored_packets', 0)}\n"
            f"RTO rate: {rto_rate_display}\n"
            f"Packet statuses: {json.dumps(packets, indent=2, ensure_ascii=False)}\n"
            f"RTO statuses: {json.dumps(rto_statuses, indent=2, ensure_ascii=False)}\n"
            f"Ignored statuses: {json.dumps(ignored_statuses, indent=2, ensure_ascii=False)}\n"
        )
        cards = "".join(
            '<td style="width:33%;padding:12px;border:1px solid #e5e7eb;'
            'background:#fff;text-align:center">'
            f'<div style="font-size:12px;color:#6b7280">{escape(label)}</div>'
            f'<div style="font-size:24px;font-weight:700;color:#111827">{escape(str(value))}</div>'
            "</td>"
            for label, value in (
                ("Matched packets", sku_summary.get("matched_packets", 0)),
                ("Ignored packets", sku_summary.get("ignored_packets", 0)),
                ("RTO rate", rto_rate_display),
            )
        )
        sku_sections.append(
            '<section style="margin-top:24px">'
            f'<h2 style="font-size:18px;margin:0 0 10px">{escape(str(name))}</h2>'
            f'<p style="margin:0 0 10px;color:#4b5563;font-size:13px">SKU IDs: {escape(", ".join(str(value) for value in sku_ids))}</p>'
            f'<table role="presentation" style="width:100%;border-collapse:collapse"><tr>{cards}</tr></table>'
            f"{_render_table('Packet status', packets)}"
            f"{_render_table('RTO status breakdown', rto_statuses)}"
            f"{_render_table('Ignored status breakdown', ignored_statuses)}"
            "</section>"
        )
    text_body += (
        "\nStatus keywords: "
        f"{json.dumps(status_keywords, indent=2, ensure_ascii=False)}\n"
    )
    keywords = "".join(
        "<li>"
        f"<strong>{escape(str(key).replace('_', ' ').title())}:</strong> "
        f"{escape(str(value))}</li>"
        for key, value in status_keywords.items()
    )
    html_body = (
        '<div style="margin:0;background:#f3f4f6;padding:24px;font-family:Arial,sans-serif;'
        'color:#111827">'
        '<div style="max-width:680px;margin:0 auto;background:#f9fafb;padding:24px;'
        'border-radius:10px">'
        '<div style="font-size:12px;font-weight:700;letter-spacing:.08em;color:#2563eb;'
        'text-transform:uppercase">Shipment report</div>'
        '<h1 style="font-size:24px;margin:8px 0 4px">Status Summary</h1>'
        '<p style="margin:0;color:#4b5563">'
        f"{escape(str(result.get('from', '')))} to {escape(str(result.get('to', '')))}</p>"
        '<p style="margin:8px 0 20px;color:#4b5563">'
        f"<strong>Fetched orders:</strong> {escape(str(result.get('fetched_orders', 0)))}</p>"
        f"{''.join(sku_sections)}"
        '<h2 style="font-size:16px;margin:24px 0 8px">Status matching keywords</h2>'
        f'<ul style="padding-left:20px;color:#4b5563">{keywords}</ul>'
        '<div style="margin-top:24px;padding-top:16px;border-top:1px solid #d1d5db;'
        'font-size:12px;color:#6b7280">'
        f"Job ID: {escape(str(job_id))}<br>"
        f'Status URL: /api/shipments/status-summary/runs/{escape(str(job_id))}'
        "</div></div></div>"
    )
    return text_body, html_body


def _generic_job_email_bodies(title, job_id, result):
    text_body = (
        f"{title} job completed.\n"
        f"Job ID: {job_id}\n\n"
        f"Complete result details (JSON):\n"
        f"{json.dumps(result, indent=2, ensure_ascii=False, default=str)}\n"
    )
    metric_keys = (
        "fetched_orders", "orders_fetched", "discounted_orders_count", "lost_packets_count",
        "shipments_checked", "breaches_found", "movement_concerns_found",
    )
    metrics = [(key, result[key]) for key in metric_keys if key in result]
    metric_cards = "".join(
        '<td style="padding:12px;border:1px solid #e5e7eb;background:#fff;text-align:center">'
        f'<div style="font-size:12px;color:#6b7280">{escape(_human_label(key))}</div>'
        f'<div style="font-size:24px;font-weight:700;color:#111827">{escape(str(value))}</div></td>'
        for key, value in metrics
    )
    metric_keys = {key for key, _ in metrics}
    overview = {
        _human_label(key): value
        for key, value in result.items()
        if key not in metric_keys and not isinstance(value, (dict, list, tuple))
    }
    sections = []
    for key, value in result.items():
        title_text = _human_label(key)
        if isinstance(value, dict):
            sections.append(_render_table(title_text, value))
        elif isinstance(value, (list, tuple)):
            if value and all(isinstance(item, dict) for item in value):
                columns = list(dict.fromkeys(column for item in value for column in item))
                headers = "".join(
                    f'<th style="padding:8px 10px;text-align:left;background:#eff6ff;'
                    f'border-bottom:1px solid #dbe3ee">{escape(_human_label(column))}</th>'
                    for column in columns
                )
                rows = "".join(
                    "<tr>" + "".join(
                        '<td style="padding:8px 10px;border-bottom:1px solid #e5e7eb;vertical-align:top">'
                        f"{_render_job_cell(column, item.get(column))}</td>"
                        for column in columns
                    ) + "</tr>"
                    for item in value
                )
                sections.append(
                    f'<h2 style="font-size:16px;margin:24px 0 8px">{escape(title_text)} ({len(value)})</h2>'
                    '<div style="overflow-x:auto"><table role="presentation" style="width:100%;'
                    f'border-collapse:collapse;background:#fff;border:1px solid #e5e7eb">'
                    f"<thead><tr>{headers}</tr></thead><tbody>{rows}</tbody></table></div>"
                )
            elif value:
                if key in {"awb_codes", "breached_awbs"}:
                    cells = [
                        '<td style="padding:7px 10px;border:1px solid #e5e7eb;'
                        'background:#fff;font-family:monospace">'
                        f"{escape(str(item))}</td>"
                        for item in value
                    ]
                    rows = "".join(
                        "<tr>" + "".join(cells[index:index + 4]) + "</tr>"
                        for index in range(0, len(cells), 4)
                    )
                    content = (
                        '<div style="overflow-x:auto"><table role="presentation" '
                        f'style="border-collapse:collapse"><tbody>{rows}</tbody></table></div>'
                    )
                else:
                    items = "".join(
                        '<li style="padding:3px 0;overflow-wrap:anywhere">'
                        f"{escape(json.dumps(item, ensure_ascii=False, default=str) if isinstance(item, (dict, list)) else str(item))}</li>"
                        for item in value
                    )
                    content = f'<ul style="margin:0;padding-left:20px;color:#374151">{items}</ul>'
                sections.append(
                    f'<h2 style="font-size:16px;margin:24px 0 8px">{escape(title_text)} ({len(value)})</h2>'
                    f"{content}"
                )
            else:
                sections.append(_render_table(title_text, {"Count": 0}))

    overview_html = _render_table("Run details", overview) if overview else ""
    html_body = (
        '<div style="margin:0;background:#f3f4f6;padding:24px;font-family:Arial,sans-serif;'
        'color:#111827"><div style="max-width:760px;margin:0 auto;background:#f9fafb;'
        'padding:24px;border-radius:10px">'
        '<div style="font-size:12px;font-weight:700;letter-spacing:.08em;color:#2563eb;'
        'text-transform:uppercase">Job report</div>'
        f'<h1 style="font-size:24px;margin:8px 0 20px">{escape(title)} completed</h1>'
        + (f'<table role="presentation" style="width:100%;border-collapse:collapse"><tr>{metric_cards}</tr></table>' if metric_cards else "")
        + overview_html
        + "".join(sections)
        + '<div style="margin-top:24px;padding-top:16px;border-top:1px solid #d1d5db;'
        'font-size:12px;color:#6b7280">'
        f"Job ID: {escape(str(job_id))}</div></div></div>"
    )
    return text_body, html_body


def send_shipment_status_summary_email(
    settings, job_id, result, test=False, recipients_setting=None, job_title=None
):
    """Send a job completion email to the selected configured recipient list."""
    recipients_setting = (
        recipients_setting
        if recipients_setting is not None
        else settings.shipment_status_summary_email_to
    )
    recipients = [
        address.strip()
        for address in re.split(r"[,;\n]+", recipients_setting or "")
        if address.strip()
    ]
    if not (
        settings.gmail_app_email
        and settings.gmail_app_password
        and recipients
    ):
        return False

    message = EmailMessage()
    if test:
        subject = "Shipment status summary SMTP test"
    elif job_title:
        subject = f"{job_title} completed"
    else:
        subject = f"Shipment status summary: {result['from']} to {result['to']}"
    message["Subject"] = subject
    message["From"] = settings.gmail_app_email
    message["To"] = ", ".join(recipients)
    if test:
        text_body = (
            "This is a test email from the shipment status summary SMTP integration.\n"
            "If you received it, Gmail SMTP authentication and delivery are working.\n"
        )
        html_body = (
            '<div style="font-family:Arial,sans-serif;color:#111827;padding:24px">'
            '<h1 style="font-size:22px">Shipment summary email test</h1>'
            '<p>If you received this message, Gmail SMTP authentication and delivery are working.</p>'
            "</div>"
        )
        message.set_content(
            text_body
        )
        message.add_alternative(html_body, subtype="html")
    else:
        if job_title:
            text_body, html_body = _generic_job_email_bodies(job_title, job_id, result)
        else:
            text_body, html_body = _summary_email_bodies(job_id, result)
        message.set_content(text_body)
        message.add_alternative(html_body, subtype="html")

    return _send_smtp_message(settings, message, recipients)


def send_shiprocket_escalation_email(settings, awb_code):
    recipients = [
        address.strip()
        for address in re.split(r"[,;\n]+", settings.shipment_escalation_email_to or "")
        if address.strip()
    ]
    if not (settings.gmail_app_email and settings.gmail_app_password and recipients):
        raise RuntimeError(
            "Configure GMAIL_APP_EMAIL, GMAIL_APP_PASSWORD, and "
            "SHIPROCKET_ESCALATION_EMAIL_TO before sending escalations."
        )

    tracking_url = f"https://auraynia.shiprocket.co/tracking/{awb_code}"
    text_body = (
        "Dear Team Shiprocket,\n\n"
        "I'm writing about a shipment that was shipped a few days back. "
        "The tracking movement is concerning and needs immediate investigation.\n\n"
        f"AWB - {awb_code}\n\n"
        f"{tracking_url}\n\n"
        "We request you to immediately:\n\n"
        "Investigate why the shipment is stuck at a location.\n\n"
        "Provide a confirmed delivery timeline.\n\n"
        "Ensure this shipment is prioritized and delivered without further delay.\n\n"
        "Prevent any incorrect RTO initiation due to courier delay.\n\n"
        "Please treat this as a high priority escalation, as this delay is impacting "
        "customer experience and business operations.\n\n"
        "Awaiting your urgent response and resolution.\n\n"
        "Warm Regards,\n"
        "Team Auraynia"
    )
    html_body = (
        '<div style="font-family:Arial,sans-serif;color:#111827;line-height:1.6">'
        "<p>Dear Team Shiprocket,</p>"
        "<p>I'm writing about a shipment that was shipped a few days back. "
        "The tracking movement is concerning and needs immediate investigation.</p>"
        f"<p><strong>AWB - {escape(awb_code)}</strong></p>"
        f'<p><a href="{escape(tracking_url, quote=True)}">{escape(tracking_url)}</a></p>'
        "<p>We request you to immediately:</p>"
        "<ul>"
        "<li>Investigate why the shipment is stuck at a location.</li>"
        "<li>Provide a confirmed delivery timeline.</li>"
        "<li>Ensure this shipment is prioritized and delivered without further delay.</li>"
        "<li>Prevent any incorrect RTO initiation due to courier delay.</li>"
        "</ul>"
        "<p>Please treat this as a high priority escalation, as this delay is impacting "
        "customer experience and business operations.</p>"
        "<p>Awaiting your urgent response and resolution.</p>"
        "<p>Warm Regards,<br>Team Auraynia</p>"
        "</div>"
    )
    message = EmailMessage()
    message["Subject"] = f"Urgent Shipment Stuck Escalation - {awb_code}"
    message["From"] = settings.gmail_app_email
    message["To"] = ", ".join(recipients)
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    return _send_smtp_message(settings, message, recipients)


def _send_smtp_message(settings, message, recipients):
    password = settings.gmail_app_password.replace(" ", "")
    transports = (
        ("STARTTLS", 587),
        ("SSL", 465),
    )
    smtp = None
    for index, (transport, port) in enumerate(transports):
        candidate = None
        try:
            if transport == "STARTTLS":
                candidate = smtplib.SMTP("smtp.gmail.com", port, timeout=30)
                candidate.ehlo()
                candidate.starttls()
                candidate.ehlo()
            else:
                candidate = smtplib.SMTP_SSL("smtp.gmail.com", port, timeout=30)
            candidate.login(settings.gmail_app_email, password)
            smtp = candidate
            break
        except smtplib.SMTPAuthenticationError:
            if candidate is not None:
                candidate.close()
            logger.error(
                "shipment_status_summary_smtp_auth_rejected transport=%s port=%s; "
                "verify the Gmail account, App Password, and account security settings",
                transport,
                port,
            )
            raise
        except (smtplib.SMTPServerDisconnected, OSError) as error:
            if candidate is not None:
                candidate.close()
            logger.warning(
                "shipment_status_summary_smtp_connection_failed transport=%s port=%s error_type=%s",
                transport,
                port,
                type(error).__name__,
            )
            if index == len(transports) - 1:
                raise

    try:
        smtp.send_message(message, to_addrs=recipients)
        return True
    finally:
        try:
            smtp.quit()
        except (smtplib.SMTPServerDisconnected, OSError):
            smtp.close()
