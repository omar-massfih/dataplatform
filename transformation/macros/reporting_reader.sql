{% macro reporting_reader() %}
    {% set reader = env_var('REPORTING_READER', '') %}
    {% if reader %}
        grant usage on schema {{ adapter.quote(this.schema) }} to {{ adapter.quote(reader) }};
        grant select on {{ this }} to {{ adapter.quote(reader) }}
    {% else %}
        select 1
    {% endif %}
{% endmacro %}
