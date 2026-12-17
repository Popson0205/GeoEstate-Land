-- The licensed surveyors an office accepts submissions from, and what they submitted.
ALTER TABLE settings ADD COLUMN IF NOT EXISTS surveyor_portal boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS surveyors (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL,
  name text NOT NULL,
  email text NOT NULL,                       -- lower-case: the surveyor signs in with the GeoEstate ID on this email
  surcon_no text NOT NULL DEFAULT '',        -- registration number with the surveyors' regulator
  firm text NOT NULL DEFAULT '',
  valid_until date,                          -- licence or accreditation expiry; none = until suspended
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
  added_by_name text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, email)
);

CREATE TABLE IF NOT EXISTS submissions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL,
  surveyor_id uuid NOT NULL REFERENCES surveyors ON DELETE CASCADE,
  parcel_id uuid NOT NULL,
  plan_no text NOT NULL DEFAULT '',
  client_name text NOT NULL DEFAULT '',      -- who the plan was prepared for
  filename text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS submissions_surveyor_idx ON submissions (surveyor_id, created_at DESC);
