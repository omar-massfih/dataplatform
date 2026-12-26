FROM apache/airflow:3.4.1-python3.13

COPY --chown=airflow:root dags /opt/airflow/dags

RUN pip install --no-cache-dir \
    apache-airflow-providers-cncf-kubernetes==12.1.0

CMD ["standalone"]
