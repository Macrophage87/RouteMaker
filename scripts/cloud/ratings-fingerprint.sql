-- The home ratings a beta install from the cloud box carries: one line, written at launch
-- (send-inputs.sh, MANIFEST.txt's ratings=) and again at the owner's go
-- (import-result.sh --approve-beta). The beta's update replaces override, junction_override
-- and avoid_junction with the box's copy, so any change here after launch is missing there.
-- Review's reopenings are left out, as import_cloud_build leaves them out: they wait for the
-- next rebuild. avoid_junction's plan counters change on every plan, so only its rating counts.
SELECT 'override=' || o.n || ':' || o.h || ' junction_override=' || j.n || ':' || j.h
	|| ' avoid_junction=' || a.n || ':' || a.h
	|| ' newest=' || coalesce(to_char(greatest(o.t, j.t, a.t) AT TIME ZONE 'UTC', 'YYYYMMDD"T"HH24MISS"Z"'), 'none')
FROM (SELECT count(*) AS n, coalesce(md5(string_agg(r::text, E'\n' ORDER BY r.id)), '-') AS h,
		max(greatest(r.approved_at, r.superseded_at)) AS t
	FROM override r WHERE r.approved AND NOT (r.kind = 'access' AND r.source = 'review')) o,
	(SELECT count(*) FILTER (WHERE r.active) AS n,
		coalesce(md5(string_agg(r::text, E'\n' ORDER BY r.id) FILTER (WHERE r.active)), '-') AS h,
		max(greatest(r.created_at, r.withdrawn_at)) AS t
	FROM junction_override r) j,
	(SELECT count(*) AS n,
		coalesce(md5(string_agg((r.id, r.name, r.location, r.reason, r.approved_at)::text, E'\n' ORDER BY r.id)), '-') AS h,
		max(r.approved_at) AS t
	FROM avoid_junction r WHERE r.approved) a
