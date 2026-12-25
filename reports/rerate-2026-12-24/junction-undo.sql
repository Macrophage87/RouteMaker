-- Undo of junction-load.sql, from the undo files it wrote and junction-patch.csv. Same
-- -v finish=ROLLBACK|COMMIT. A row changed again since the load keeps its later rating.
BEGIN;
SET LOCAL lock_timeout = '10s';
CREATE TEMP TABLE p (junction text, node bigint,
  oc float8, ocd float8, ol float8, old_ float8, oa float8, oad float8,
  nc float8, ncd float8, nl float8, nld float8, na float8, nad float8, new_junction text);
\copy p FROM 'junction-patch.csv' CSV HEADER
CREATE TEMP TABLE hit (id bigint, junction text, node bigint, cross_stress float8,
  cross_delay_s float8, left_stress float8, left_delay_s float8, along_stress float8,
  along_delay_s float8, loaded_at timestamptz);
\copy hit FROM 'undo-ratings.csv' CSV HEADER
CREATE TEMP TABLE fhit (id bigint, junction text, facts jsonb, rated text, source text, changed text);
\copy fhit FROM 'undo-facts.csv' CSV HEADER FORCE NOT NULL rated, source, changed
WITH back AS (
  UPDATE core_junctionrater t
  SET junction = h.junction, cross_stress = h.cross_stress, cross_delay_s = h.cross_delay_s,
      left_stress = h.left_stress, left_delay_s = h.left_delay_s,
      along_stress = h.along_stress, along_delay_s = h.along_delay_s, loaded_at = h.loaded_at
  FROM hit h JOIN p ON p.node = h.node
  WHERE h.id = t.id AND t.junction = p.new_junction
    AND (t.cross_stress, t.cross_delay_s, t.left_stress, t.left_delay_s, t.along_stress,
         t.along_delay_s) IS NOT DISTINCT FROM (p.nc, p.ncd, p.nl, p.nld, p.na, p.nad)
  RETURNING 1)
SELECT (SELECT count(*) FROM hit) AS rows_in_undo, count(*) AS rows_back FROM back;
UPDATE core_junctionratedfacts f
SET facts = h.facts, rated = h.rated, source = h.source, changed = h.changed
FROM fhit h WHERE h.id = f.id AND h.junction = f.junction AND f.source = 'rerate-2026-12-24';
DELETE FROM core_junctionratedfacts f WHERE source = 'rerate-2026-12-24-split'
  AND NOT EXISTS (SELECT 1 FROM core_junctionrater t WHERE t.junction = f.junction);
:finish;
