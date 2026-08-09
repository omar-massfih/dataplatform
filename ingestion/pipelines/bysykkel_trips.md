# bysykkel_trips — why

**Months discover themselves.** Landing reads the publisher's bucket directly
rather than naming each month:

    bucket_url: gs://data.urbansharing.com/oslobysykkel.no/trips/v1
    file_glob: "202[5-6]/*.csv"

The host is Google Cloud Storage and allows anonymous listing, so no
credential is involved. A new month appears on its own; nothing needs editing
at the month boundary, which used to be the one sharp edge here.

**The glob is bounded on purpose.** The bucket lists back to `2019/03` — 89
months, roughly 11M rows. `*/*.csv` would be an unbounded backfill into a
Postgres that OOM-killed itself loading 400k. Widen the year range
deliberately, not by accident.

**`.csv`, not `.json`.** Same columns, 8.1 MB against 21.0 MB for the current
month. dlt also ships no reader for JSON *arrays*, which is what the `.json`
files are — only newline-delimited `jsonl`. The `csv` reader here is dlt's
pandas one, which is why pandas is a runtime dependency; it takes
`**pandas_kwargs`, which the duckdb reader has no equivalent for.

Both readers infer the same dlt column types on this feed — pandas hands back
`started_at` as an ISO string and duckdb as a `datetime`, but dlt normalises
either to `timestamp`, so the switch needed no migration of the existing
table.

**Daily again, not monthly.** A closed month's file never changes while the
open one is rewritten continuously, so `modification_date` incremental
re-reads only the current month — about 8 MB, not 264 MB. The monthly schedule
existed to avoid re-fetching finished months; the incremental does that
better, so the cadence went back to daily and current-month trips are no
longer up to a month late.

**Anonymous access needs an fsspec instance.** dlt demands a real GCP service
account for a `gs://` bucket even when it is public, so `anonymous: true`
passes a `gcsfs.GCSFileSystem(token="anon")` as `credentials`, which bypasses
that resolution.

**Bronze's key is composite** — `[started_at, start_station_id,
end_station_id]` — because the feed carries no trip id. `started_at` is
millisecond-precision, so a collision needs two bikes leaving one station in
the same millisecond for the same destination.

**Incomplete trips are kept.** A row with no `end_station_id` never finished;
neither landing nor bronze filters. Dropping them is silver's call.
