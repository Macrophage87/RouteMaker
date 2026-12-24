-- Junction ratings whose roads changed, 2026-12-24. Run in the folder holding the two .csv files:
--   psql -v ON_ERROR_STOP=1 -v finish=ROLLBACK -f junction-load.sql   (dry run)
--   psql -v ON_ERROR_STOP=1 -v finish=COMMIT   -f junction-load.sql
-- A junction changes only where every patched row still holds its old values. The real run
-- writes undo-ratings.csv and undo-facts.csv first, and refuses to run where they exist.
\set have_undo `test -e undo-ratings.csv && echo 1 || echo 0`
SELECT :'finish' = 'COMMIT' AS real, :'finish' = 'COMMIT' AND :have_undo = 1 AS stop \gset
\if :stop
  DO $$ BEGIN RAISE EXCEPTION 'undo-ratings.csv exists: this load has run here'; END $$;
\endif
BEGIN;
SET LOCAL lock_timeout = '10s';
CREATE TEMP TABLE p (junction text, node bigint,
  oc float8, ocd float8, ol float8, old_ float8, oa float8, oad float8,
  nc float8, ncd float8, nl float8, nld float8, na float8, nad float8, new_junction text);
\copy p FROM 'junction-patch.csv' CSV HEADER
CREATE TEMP TABLE q (junction text, old_facts jsonb, new_facts jsonb);
\copy q FROM 'junction-facts-patch.csv' CSV HEADER
CREATE TEMP TABLE hit AS
SELECT t.id, t.junction, t.node, t.cross_stress, t.cross_delay_s, t.left_stress, t.left_delay_s,
       t.along_stress, t.along_delay_s, t.loaded_at
FROM core_junctionrater t JOIN p ON p.node = t.node AND p.junction = t.junction
WHERE (t.cross_stress, t.cross_delay_s, t.left_stress, t.left_delay_s, t.along_stress,
       t.along_delay_s) IS NOT DISTINCT FROM (p.oc, p.ocd, p.ol, p.old_, p.oa, p.oad);
DELETE FROM hit WHERE junction IN (
  SELECT p.junction FROM p LEFT JOIN hit h ON h.node = p.node WHERE h.id IS NULL);
-- Facts: an existing row only if still as read; a split corner's new junction gets its own.
CREATE TEMP TABLE fhit AS
SELECT f.id, f.junction, f.facts, f.rated, f.source, f.changed
FROM core_junctionratedfacts f JOIN q ON q.junction = f.junction AND f.facts = q.old_facts
WHERE f.junction NOT IN (SELECT junction FROM p) OR f.junction IN (SELECT junction FROM hit);
\if :real
\copy hit TO 'undo-ratings.csv' CSV HEADER
\copy fhit TO 'undo-facts.csv' CSV HEADER
\endif
UPDATE core_junctionrater t
SET cross_stress = p.nc, cross_delay_s = p.ncd, left_stress = p.nl, left_delay_s = p.nld,
    along_stress = p.na, along_delay_s = p.nad, junction = p.new_junction, loaded_at = now()
FROM p, hit WHERE hit.id = t.id AND p.node = t.node;
UPDATE core_junctionratedfacts f
SET facts = q.new_facts, rated = '2026-12-24', source = 'rerate-2026-12-24', changed = ''
FROM q, fhit WHERE fhit.id = f.id AND q.junction = f.junction;
INSERT INTO core_junctionratedfacts (junction, facts, rated, source, changed)
SELECT q.junction, q.new_facts, '2026-12-24', 'rerate-2026-12-24-split', ''
FROM q WHERE q.old_facts IS NULL AND q.junction IN (
  SELECT p.new_junction FROM p JOIN hit ON hit.node = p.node);
SELECT (SELECT count(*) FROM p) AS rows_in_file, (SELECT count(*) FROM hit) AS rows_updated,
       (SELECT count(*) FROM q) AS facts_in_file, (SELECT count(*) FROM fhit) AS facts_updated,
       (SELECT count(*) FROM core_junctionratedfacts WHERE source = 'rerate-2026-12-24-split')
         AS facts_added, (SELECT count(*) FROM core_junctionrater) AS table_rows;
:finish;
