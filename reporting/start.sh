set -eu
superset db upgrade
superset init
python /app/reporting/reconcile.py
exec gunicorn --bind 0.0.0.0:8088 --workers 2 --threads 4 --timeout 60 'superset.app:create_app()'
