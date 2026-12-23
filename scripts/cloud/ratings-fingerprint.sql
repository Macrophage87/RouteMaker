-- The home ratings a beta install from the cloud box carries: one line, written at launch
-- (send-inputs.sh, MANIFEST.txt's ratings=) and again at the owner's go
-- (import-result.sh --approve-beta). The beta's update replaces override, junction_override
-- and avoid_junction with the box's copy, so any change here after launch is missing there.
-- Review's reopenings are left out, as import_cloud_build leaves them out: they wait for the
-- next rebuild. avoid_junction's plan counters change on every plan, so only its rating counts.
--
-- Each table's hash is two-level, so no value ever holds more than one block's row hashes:
-- md5 of each row's text, those joined in id order within a block of 10,000 ids and hashed,
-- then the block hashes joined in block order and hashed. One string_agg of every row's text
-- passed PostgreSQL's 1 GB limit at 1.6 million override rows (v0.46.0). The first word, fp=2,
-- names this way of hashing: import-result.sh compares two fingerprints only when it matches.
SELECT 'fp=2 override=' || o.n || ':' || oh.h || ' junction_override=' || j.n || ':' || jh.h
	|| ' avoid_junction=' || a.n || ':' || ah.h
	|| ' newest=' || coalesce(to_char(greatest(o.t, j.t, a.t) AT TIME ZONE 'UTC', 'YYYYMMDD"T"HH24MISS"Z"'), 'none')
FROM (SELECT count(*) AS n, max(greatest(r.approved_at, r.superseded_at)) AS t
	FROM override r WHERE r.approved AND NOT (r.kind = 'access' AND r.source = 'review')) o,
	(SELECT coalesce(md5(string_agg(b.h, '' ORDER BY b.k)), '-') AS h
	FROM (SELECT r.id / 10000 AS k, md5(string_agg(md5(r::text), '' ORDER BY r.id)) AS h
		FROM override r WHERE r.approved AND NOT (r.kind = 'access' AND r.source = 'review')
		GROUP BY 1) b) oh,
	(SELECT count(*) FILTER (WHERE r.active) AS n, max(greatest(r.created_at, r.withdrawn_at)) AS t
	FROM junction_override r) j,
	(SELECT coalesce(md5(string_agg(b.h, '' ORDER BY b.k)), '-') AS h
	FROM (SELECT r.id / 10000 AS k, md5(string_agg(md5(r::text), '' ORDER BY r.id)) AS h
		FROM junction_override r WHERE r.active GROUP BY 1) b) jh,
	(SELECT count(*) AS n, max(r.approved_at) AS t FROM avoid_junction r WHERE r.approved) a,
	(SELECT coalesce(md5(string_agg(b.h, '' ORDER BY b.k)), '-') AS h
	FROM (SELECT r.id / 10000 AS k,
			md5(string_agg(md5((r.id, r.name, r.location, r.reason, r.approved_at)::text), ''
				ORDER BY r.id)) AS h
		FROM avoid_junction r WHERE r.approved GROUP BY 1) b) ah
