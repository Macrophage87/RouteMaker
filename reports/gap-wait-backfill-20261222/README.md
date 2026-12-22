# Gap-wait backfill, 2026-12-22

`cross-delay-patch.csv`: the rated junctions whose crossing wait (`cross_delay_s`) becomes the computed gap wait (`routemaker.gap_wait`, Furth et al. 2026). It covers junctions with no signal or all-way stop that have a traffic count, are unchanged since before the 2026-12-22 rating loads, and are not flagged for raters. Stress levels and other movements are unchanged. A row applies only where the stored value still equals `old_cross_delay_s`. Built from the 2026-12-22 PC table (1,399,205 junctions) and the 20261222 junction export.
