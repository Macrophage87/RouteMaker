-- 24 crossing waits loaded on 2026-12-24 from the old facts, corrected to the new ones.
--   psql -v ON_ERROR_STOP=1 -v finish=ROLLBACK -f junction-waits-fix.sql   (then finish=COMMIT)
-- Updates 24 rows, or stops. Swap old_s and new_s to undo.
BEGIN;
SET LOCAL lock_timeout = '10s';
CREATE TEMP TABLE w (junction text, node bigint, old_s float8, new_s float8);
INSERT INTO w VALUES
  ('j11203452650', 11203452650, 9, 7),
  ('j12875348763', 12875348763, 5, 4),
  ('j13248739047', 13248739047, 12, 10),
  ('j1691334298', 1691334298, 6, 8),
  ('j218209408', 218209408, 19, 54),
  ('j218209408', 2542503936, 19, 54),
  ('j218209408', 12413001894, 19, 54),
  ('j218209408', 12413001895, 19, 54),
  ('j218209408', 12413001897, 19, 54),
  ('j218209408', 12413001899, 19, 54),
  ('j218246467', 218246467, 5, 4),
  ('j262244123', 262244123, 16, 9),
  ('j262244123', 829672714, 16, 9),
  ('j262244123', 3850674657, 16, 9),
  ('j575531861', 575531861, 16, 9),
  ('j575531861', 575531863, 16, 9),
  ('j6874239208', 6874239208, 4, 3),
  ('j6945482866', 6945482866, 5, 4),
  ('j697212467', 697212467, 6, 4),
  ('j697212467', 1905080124, 6, 4),
  ('j697212467', 9750129332, 6, 4),
  ('j697212467', 9750129333, 6, 4),
  ('j697212467', 9750129382, 6, 4),
  ('j9020256190', 9020256190, 6, 5);
DO $$
DECLARE n int;
BEGIN
  UPDATE core_junctionrater t SET cross_delay_s = w.new_s, loaded_at = now()
  FROM w WHERE t.junction = w.junction AND t.node = w.node AND t.cross_delay_s = w.old_s;
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 24 THEN RAISE EXCEPTION '% rows match, expected 24', n; END IF;
END $$;
SELECT count(*) AS rows_now_right FROM core_junctionrater t JOIN w USING (junction, node)
WHERE t.cross_delay_s = w.new_s;
:finish;
