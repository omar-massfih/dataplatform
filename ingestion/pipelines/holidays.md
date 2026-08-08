# holidays — why

**Years are listed by hand.** The year sits in the path, so a new year needs a
line added. Same shape as the trip months, but the annual schedule makes
re-fetching all of them trivial.

**Silver's key is `[date, local_name]`, not `date`.** 17 May 2027 is two
holidays; deduplicating on date alone would drop one.

**`max_table_nesting: 0` is not the default.** Unset means effectively
unlimited nesting, which would put `types` in a `public_holidays__types` child
table joined on `_dlt_parent_id`s dlt regenerates every run.
