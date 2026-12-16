-- Part 5: ground rent and fees. A charge is money owed on a parcel (a year's ground rent on its title, a fee for an
-- instrument, a survey fee…); a payment is money received against one charge, with a receipt number. Nothing is
-- deleted: a charge is cancelled or waived (with the reason), a payment is voided (with the reason), and what is owed
-- is always the charge less the payments that stand.

ALTER TABLE settings
  ADD COLUMN charge_next int NOT NULL DEFAULT 1,
  ADD COLUMN receipt_next int NOT NULL DEFAULT 1,
  -- simple interest a year on what is overdue, as a percentage (0 = none)
  ADD COLUMN late_penalty_pct numeric(5,2) NOT NULL DEFAULT 0 CHECK (late_penalty_pct BETWEEN 0 AND 100),
  -- the day each year's ground rent falls due
  ADD COLUMN rent_due_month int NOT NULL DEFAULT 1 CHECK (rent_due_month BETWEEN 1 AND 12),
  ADD COLUMN rent_due_day int NOT NULL DEFAULT 1 CHECK (rent_due_day BETWEEN 1 AND 28),
  -- fees for instruments: {"flat": {"grant": 50000}, "pct": {"transfer": 2.5}} (flat naira, and a percentage of the consideration)
  ADD COLUMN fee_schedule jsonb NOT NULL DEFAULT '{}',
  -- whether overdue ground rent stops a transfer or mortgage being registered (otherwise it is only a warning)
  ADD COLUMN block_on_arrears boolean NOT NULL DEFAULT false;

CREATE TABLE charges (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL,
  number text NOT NULL,                              -- DN/2026/000123
  parcel_id uuid NOT NULL REFERENCES parcels,
  title_id uuid REFERENCES titles,
  instrument_id uuid REFERENCES instruments,
  party_id uuid REFERENCES parties,                  -- who is asked to pay
  kind text NOT NULL CHECK (kind IN ('ground_rent','instrument_fee','survey_fee','penalty','other')),
  description text NOT NULL DEFAULT '',
  period_year int,                                   -- the year a ground rent is for
  amount_ngn numeric(14,2) NOT NULL CHECK (amount_ngn > 0),
  due_on date NOT NULL,
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','waived','cancelled')),
  closed_by_name text, closed_at timestamptz, closed_note text NOT NULL DEFAULT '',
  raised_by text NOT NULL, raised_by_name text NOT NULL, raised_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, number)
);
CREATE INDEX charges_parcel_idx ON charges (parcel_id, due_on DESC);
CREATE INDEX charges_org_due_idx ON charges (org_id, due_on) WHERE status = 'open';
CREATE INDEX charges_party_idx ON charges (party_id) WHERE status = 'open';
-- one ground rent for a title for a year, and one fee for an instrument, unless the first was cancelled
CREATE UNIQUE INDEX charges_rent_year_idx ON charges (title_id, period_year) WHERE kind = 'ground_rent' AND status <> 'cancelled';
CREATE UNIQUE INDEX charges_instrument_fee_idx ON charges (instrument_id) WHERE kind = 'instrument_fee' AND status <> 'cancelled';

CREATE TABLE payments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL,
  charge_id uuid NOT NULL REFERENCES charges,
  receipt_no text NOT NULL,                          -- RCT/2026/000123
  amount_ngn numeric(14,2) NOT NULL CHECK (amount_ngn > 0),
  paid_on date NOT NULL,
  method text NOT NULL DEFAULT 'transfer' CHECK (method IN ('cash','transfer','bank','pos','cheque','online','other')),
  reference text NOT NULL DEFAULT '',                -- bank teller or Remita RRR, cheque number…
  note text NOT NULL DEFAULT '',
  received_by text NOT NULL, received_by_name text NOT NULL, received_at timestamptz NOT NULL DEFAULT now(),
  voided_at timestamptz, voided_by_name text, void_reason text NOT NULL DEFAULT '',
  UNIQUE (org_id, receipt_no)
);
CREATE INDEX payments_charge_idx ON payments (charge_id) WHERE voided_at IS NULL;
