# bysykkel_stations — why

**Grain is one station per run, not one station.** Appending daily means a
renamed or removed station stays in the history a trip can join to. Getting
"current" needs `distinct on (station_id) … order by _dlt_load_id desc`.

**`max_table_nesting: 0` is not the default.** Unset means effectively
unlimited nesting, which would spawn child tables of `station_area`'s raw
coordinate pairs, joined on `_dlt_parent_id`s dlt regenerates every run.

**`station_id` is left as a string.** GBFS sends it as a string, the trip feed
as a number. Casting it here would make bronze disagree with the API, so the
join stays text-to-bigint until silver reconciles them. The id spaces do
match — 268 of 269 ids seen in a month of trips are in the current snapshot.
