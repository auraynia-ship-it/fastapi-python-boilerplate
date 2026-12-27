# Cron jobs

Vercel schedules these five endpoints daily. Times below are shown in UTC and India Standard Time (IST).

| Endpoint | Schedule (UTC / IST) | What it does | Files and email |
| --- | --- | --- | --- |
| `/api/jobs/data-retention/run` | 04:00 / 09:30 | Deletes rows older than seven days from `shipment_edd_breaches`, `shipment_snapshots`, `shipment_edd_job_runs`, `shopify_webhook_events`, and `shopify_meta_attribution`. | No report files or email. Deletes database rows. |
| `/api/jobs/discounted-orders/run` | 13:30 / 19:00 | Fetches orders from the previous 30-day period, selects orders with a positive discount, and stores the results and job status in Supabase. | No files. Sends a completion email when recipient and Gmail SMTP settings are configured. |
| `/api/jobs/shipment-status-summary/run` | 14:30 / 20:00 | Fetches orders from the previous 30-day period and summarizes shipment statuses and RTO rates for configured SKUs. Stores the result and job status in Supabase. | No files. Sends a completion email when recipient and Gmail SMTP settings are configured. |
| `/api/jobs/shipment-movement-concerns/run` | 15:30 / 21:00 | Checks recent Shiprocket shipments using live tracking activities in batches of up to 50 AWBs. Flags movement or delivery concerns, including open shipments past their EDD and shipments Shiprocket marks delayed or EDD-updated. The report includes the current EDD, `updated_edd_date`, and signed action links when configured. Previously escalated or manually resolved AWBs are skipped. | Creates a dated CSV under `EDD_REPORT_DIR` (on Vercel, defaults to `/tmp/shipment_edd_reports`). Uploads it to Vercel Blob when `BLOB_READ_WRITE_TOKEN` is configured. Sends a completion email when recipient and Gmail SMTP settings are configured. |

## Email configuration

Completion emails require both Gmail SMTP credentials (`GMAIL_APP_EMAIL` and `GMAIL_APP_PASSWORD`) and the job's recipient setting:

- Discounted orders: `DISCOUNTED_ORDERS_EMAIL_TO`
- Shipment status summary: `SHIPMENT_STATUS_SUMMARY_EMAIL_TO`
- Shipment movement concerns: `SHIPMENT_MOVEMENT_CONCERNS_EMAIL_TO`
- Shiprocket escalation recipient: `SHIPROCKET_ESCALATION_EMAIL_TO`

Recipients may be separated by commas, semicolons, or newlines. If credentials or recipients are missing, the email is skipped.

## Notes

- All five cron endpoints require the `CRON_SECRET` authorization setting.
- Configure `APP_BASE_URL` to the public app origin for action links. Links are signed with `CRON_SECRET` and expire after 30 days.
- `/tmp` files on Vercel are local to the function environment. Blob uploads are separate and depend on the configured blob token.
- Data retention uses the database `created_at` timestamp and does not create report files.
