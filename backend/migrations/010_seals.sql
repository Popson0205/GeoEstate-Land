-- A surveyor's seal, and who has checked it. The seal belongs to the person (their email, as signed in with GeoEstate ID); every
-- office that accepts them checks it for itself, because a seal is a legal mark: an office never shows a seal it has not verified.
CREATE TABLE IF NOT EXISTS seals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email text NOT NULL,                           -- lower-case
  mime text NOT NULL CHECK (mime IN ('image/png', 'image/jpeg', 'image/webp')),
  data bytea NOT NULL,
  sha256 text NOT NULL,
  uploaded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS seals_email_idx ON seals (email, uploaded_at DESC);

-- per office: the seal this office verified for the surveyor (a newer upload waits for review; this one stays in use until then),
-- and the seal it turned down, with the reason.
ALTER TABLE surveyors ADD COLUMN IF NOT EXISTS seal_id uuid REFERENCES seals(id);
ALTER TABLE surveyors ADD COLUMN IF NOT EXISTS seal_verified_by_name text;
ALTER TABLE surveyors ADD COLUMN IF NOT EXISTS seal_verified_at timestamptz;
ALTER TABLE surveyors ADD COLUMN IF NOT EXISTS seal_rejected_id uuid REFERENCES seals(id);
ALTER TABLE surveyors ADD COLUMN IF NOT EXISTS seal_note text;

-- the surveyor who made a parcel's plan, and the seal in force when the parcel was registered (so a later seal never changes an old plan)
ALTER TABLE parcels ADD COLUMN IF NOT EXISTS surveyor_id uuid REFERENCES surveyors(id) ON DELETE SET NULL;
ALTER TABLE parcels ADD COLUMN IF NOT EXISTS seal_id uuid REFERENCES seals(id);
