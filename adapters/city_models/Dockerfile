FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
WORKDIR /opt/urban-mcp
COPY adapters/land_use/runtime.lock.txt /opt/mcp.txt
COPY adapters/city_models/runtime.lock.txt /opt/city.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /opt/mcp.txt -r /opt/city.txt && python -m pip check
# Keep dot products reproducible when projecting nearly collinear edges.
ENV OPENBLAS_CORETYPE=Katmai OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
COPY urban_mcp_city ./urban_mcp_city
COPY cases/city-models/delft.city.jsonl cases/city-models/ATTRIBUTION.md ./cases/city-models/
USER 65532:65532
ENTRYPOINT ["python", "-m", "urban_mcp_city"]
CMD ["test"]
