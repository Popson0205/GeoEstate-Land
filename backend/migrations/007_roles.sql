-- Part 6: the people of a surveyor-general's office, each with a role, and approval chains of those roles.
-- Geohub still decides who belongs to the organization; here an administrator gives each person who has signed in a
-- role in the office. A person with no role here keeps the access their Geohub role gave them.

CREATE TABLE members (
  org_id uuid NOT NULL,
  user_id text NOT NULL,                            -- the person's GeoEstate ID (sub)
  name text NOT NULL,
  email text NOT NULL DEFAULT '',
  org_role text NOT NULL DEFAULT '',                -- their role in the Geohub organization, as last seen
  role text,                                        -- their role in the office (null: none given yet)
  assigned_by_name text, assigned_at timestamptz,
  last_seen timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, user_id)
);

-- Per kind of change, the roles that approve it in order: {"parcel": ["examiner", "director", "surveyor_general"]}.
-- A kind with a chain ignores the plain count of registrars in `workflow`.
ALTER TABLE settings ADD COLUMN chains jsonb NOT NULL DEFAULT '{}';

-- Which step of a chain an approval was, and the role the approver held for it.
ALTER TABLE approvals ADD COLUMN step int, ADD COLUMN role text;
