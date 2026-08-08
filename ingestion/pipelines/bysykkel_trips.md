# bysykkel_trips — why

**Monthly, not nightly.** Each fetch is a whole ~88 MB month file and a
finished month never changes, so a nightly run re-appended ~1M rows it already
had — roughly 300M a year. `merge` used to hide that by being idempotent. The
cost is that current-month trips arrive up to a month late.

**Months are listed by hand.** There is no index endpoint (the base path
answers the literal string `placeholder`), and declarative config cannot
template "the current month" into a path. A new month needs a line added, or
ingestion quietly stops at the month boundary — the one sharp edge in this
repo.

**Silver's key is composite** — `[started_at, start_station_id,
end_station_id]` — because the feed carries no trip id. `started_at` is
millisecond-precision, so a collision needs two bikes leaving one station in
the same millisecond for the same destination.

**Incomplete trips are kept.** A row with no `end_station_id` never finished;
bronze does not filter.
