# weather — why

**A real station, not a forecast.** Forecast data for hours that already
happened is model output, and joining it to trips that already happened bakes
in a systematic error. SN18700 (Oslo–Blindern) is ~4 km from the service area.

**`referencetime` is hardcoded because dlt cannot generate it.** Frost takes
`<datetime>/<datetime>` or `latest` — no open-ended or relative form (`now`
and `P30D/now` both 400). One parameter has to carry `A/B`, and no declarative
form produces that: param-level `incremental` emits a single bare value,
`start_param`/`end_param` emit two separate parameters. `convert` would build
it but is a Python callable and cannot live in YAML. Verified by reading the
query strings dlt emits against a local server — **don't re-derive it**.

**The end date is far out on purpose.** When it passes nothing errors: the
daily run keeps succeeding against a frozen range and the table silently stops
advancing.

**`timeresolutions` and `levels` are not tuning.** Without them Frost returns
every sensor at every resolution — one 3-hour window came back as 606
observations instead of 9.

**`max_table_nesting: 0` is not the default.** Unset means effectively
unlimited nesting, which shreds each hour's readings into a child table joined
on `_dlt_parent_id`s dlt regenerates every run.

**The credential is unscoped.** `CREDENTIALS__USERNAME` applies to any
`http_basic` source, so a second one would silently pick up Frost's. It also
resolves at build time, not run time — hence the dummy in
`test_shipped_pipeline_builds`.
