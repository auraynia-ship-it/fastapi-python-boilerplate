ALTER TABLE public.shipment_snapshots
    ADD COLUMN IF NOT EXISTS edd_delayed boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS updated_edd_date text;

ALTER TABLE public.shipment_movement_concerns
    ADD COLUMN IF NOT EXISTS edd_delayed boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS updated_edd_date text;

NOTIFY pgrst, 'reload schema';
