FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
WORKDIR /opt/urban-mcp
COPY adapters/land_use/runtime.lock.txt /opt/mcp.txt
COPY adapters/electric_load/runtime.lock.txt /opt/load.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /opt/mcp.txt -r /opt/load.txt && python -m pip check
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 HOME=/tmp
COPY urban_mcp_load ./urban_mcp_load
COPY cases/electric-load ./cases/electric-load
USER 65532:65532
ENTRYPOINT ["python", "-m", "urban_mcp_load"]
CMD ["test"]
