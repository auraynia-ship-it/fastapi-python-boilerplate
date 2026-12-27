CREATE TABLE IF NOT EXISTS public.shipment_concern_actions (
    awb_code text PRIMARY KEY,
    action_type text NOT NULL CHECK (
        action_type IN ('email_escalation', 'manual_resolve')
    ),
    completed_at timestamptz NOT NULL DEFAULT now(),
    recipient text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS shipment_concern_actions_completed_at_idx
    ON public.shipment_concern_actions (completed_at);

GRANT SELECT, INSERT, UPDATE, DELETE
    ON TABLE public.shipment_concern_actions TO service_role;

NOTIFY pgrst, 'reload schema';
