FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
WORKDIR /opt/urban-mcp
COPY adapters/land_use/runtime.lock.txt /opt/requirements.txt
RUN python -m pip install --no-cache-dir -r /opt/requirements.txt && python -m pip check
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY urban_mcp_shaking ./urban_mcp_shaking
COPY cases/shaking-exposure/grid.json cases/shaking-exposure/stops.csv cases/shaking-exposure/ATTRIBUTION.md ./cases/shaking-exposure/
USER 65532:65532
ENTRYPOINT ["python", "-m", "urban_mcp_shaking"]
CMD ["test"]
