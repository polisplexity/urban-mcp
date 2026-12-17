FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
WORKDIR /opt/urban-mcp
COPY adapters/land_use/runtime.lock.txt /opt/mcp.txt
COPY adapters/queue_choice/runtime.lock.txt /opt/queue.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /opt/mcp.txt -r /opt/queue.txt && python -m pip check
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 HOME=/tmp
COPY urban_mcp_queue ./urban_mcp_queue
COPY urban_mcp_sensor/__init__.py urban_mcp_sensor/counts.py urban_mcp_sensor/prepare.py ./urban_mcp_sensor/
COPY cases/sensor-coverage/observations.csv cases/sensor-coverage/ATTRIBUTION.md ./cases/sensor-coverage/
USER 65532:65532
ENTRYPOINT ["python", "-m", "urban_mcp_queue"]
CMD ["test"]
