# MLflow 3.18.0 tracking server and AI Gateway, with a PostgreSQL driver. The stock image has no driver, and
# SQLAlchemy 2.1 maps postgresql:// to psycopg 3, so the server uses postgresql+psycopg2://.
# The CA bundle (make certs) lets pip reach PyPI behind a TLS-inspecting antivirus or proxy.
FROM ghcr.io/mlflow/mlflow:v3.18.0
COPY certs/ca-bundle.pem /certs/ca-bundle.pem
# mlflow[auth] adds Flask-WTF, which the basic-auth app (users and permissions, Chapter 14) needs.
RUN pip install --no-cache-dir --cert /certs/ca-bundle.pem psycopg2-binary==2.9.11 "mlflow[auth]==3.18.0"
