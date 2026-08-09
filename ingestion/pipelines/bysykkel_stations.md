# bysykkel_stations — why

**Landing's grain is one station per run, not one station.** Appending daily
means a renamed or removed station stays in the history a trip can join to.

**Bronze is scd2, so its grain is one station per *version*.** This is the one
dimension here that changes: a station gets renamed, moved a few metres, or
resized. A plain `merge` on `station_id` would overwrite each of those, and a
2025 trip would silently join to today's name. `merge_key: [station_id]` with
`strategy: scd2` closes the old row and opens a new one instead, stamping
`_dlt_valid_from` / `_dlt_valid_to`.

Two things to know when querying it: "current" is `where _dlt_valid_to is
null`, and a station that disappears from the feed is *not* retired — dlt only
retires absent records whose `merge_key` appears in the incoming load, so an
API having a bad morning doesn't read as 200 stations being decommissioned.

**`max_table_nesting: 0` is not the default.** Unset means effectively
unlimited nesting, which would spawn child tables of `station_area`'s raw
coordinate pairs, joined on `_dlt_parent_id`s dlt regenerates every run.

**`station_id` is left as a string in landing.** GBFS sends it as a string,
the trip feed as a number. Casting it there would make landing disagree with
the API, so the `bigint` hint sits on the bronze layer instead. Reconciling
the two id spaces properly is silver's job. They do match — 268 of 269 ids
seen in a month of trips are in the current snapshot.
