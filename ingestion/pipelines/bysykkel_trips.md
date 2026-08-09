# bysykkel_trips — why

**Monthly, not nightly.** Each fetch is a whole ~88 MB month file and a
finished month never changes, so a nightly run re-appended ~1M rows it already
had — roughly 300M a year. `merge` used to hide that by being idempotent. The
cost is that current-month trips arrive up to a month late.

**Months are listed by hand, but not because they have to be.** A new month
needs a line added or ingestion quietly stops at the month boundary — the one
sharp edge in this repo, and an avoidable one.

The claim that used to sit here — that no index endpoint exists — was wrong.
The base path does answer the literal string `placeholder`, but that is not
the index. The host is a **Google Cloud Storage** bucket
(`x-goog-metageneration`, `server: UploadServer`) and it allows anonymous
listing:

    https://data.urbansharing.com/?list-type=2&prefix=oslobysykkel.no/trips/v1/

That returns every month, untruncated, back to **2019/03** — 89 of them.
`gcsfs.GCSFileSystem(token="anon")` lists and stats the same bucket without
credentials.

Two things make an automatic version practical:

- there are **`.csv` files beside the `.json`**, same columns, 8.1 MB against
  21.0 MB for the current month — and dlt ships `read_csv` but no reader for
  JSON *arrays*, which is what the `.json` files are
- a closed month's file never changes while the current one is rewritten
  continuously (`2026/08.csv` was modified an hour before this was written),
  so `modification_date` incremental would re-read only the open month

So the shape exists:

    filesystem(bucket_url="gs://data.urbansharing.com/oslobysykkel.no/trips/v1",
               file_glob="202[5-6]/*.csv",
               incremental=incremental("modification_date")) | read_csv()

It is not built yet, and it needs a floor: 89 months is roughly 11M rows, and
this Postgres OOM-killed itself loading 400k. Discovery must be bounded by the
glob, not left as `*/*.csv`.

**Silver's key is composite** — `[started_at, start_station_id,
end_station_id]` — because the feed carries no trip id. `started_at` is
millisecond-precision, so a collision needs two bikes leaving one station in
the same millisecond for the same destination.

**Incomplete trips are kept.** A row with no `end_station_id` never finished;
bronze does not filter.
