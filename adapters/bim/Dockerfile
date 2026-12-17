FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
WORKDIR /opt/urban-mcp
COPY adapters/land_use/runtime.lock.txt /opt/mcp.txt
COPY adapters/bim/runtime.lock.txt /opt/bim.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /opt/mcp.txt -r /opt/bim.txt && python -m pip check
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 HOME=/tmp XDG_CACHE_HOME=/tmp
COPY urban_mcp_bim ./urban_mcp_bim
COPY cases/bim-footprints/slabs.ifc cases/bim-footprints/ATTRIBUTION.md ./cases/bim-footprints/
USER 65532:65532
ENTRYPOINT ["python", "-m", "urban_mcp_bim"]
CMD ["test"]
