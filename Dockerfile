# Airflow with the bprs package, and dbt in its own virtual environment.
FROM apache/airflow:slim-3.4.1-python3.13

COPY pyproject.toml uv.lock /opt/bprs/

# dbt has many dependencies of its own, so it is kept apart: /opt/airflow/dbt-env/bin/dbt
# It uses Python 3.12, because one of them (mmh3) is not ready-made for 3.13.
RUN cd /opt/bprs \
    && UV_PROJECT_ENVIRONMENT=/opt/airflow/dbt-env \
       uv sync --frozen --no-cache --only-group dbt --python 3.12 --managed-python

# Airflow publishes a list of package versions that work together; bprs follows it too.
COPY src /opt/bprs/src
RUN pip install --no-cache-dir \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.13.txt" \
    "apache-airflow==3.4.1" apache-airflow-providers-postgres asyncpg /opt/bprs

# Created here so that the Docker volumes belong to the airflow user.
RUN mkdir -p /opt/airflow/secrets
