FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
WORKDIR /opt/urban-mcp
RUN apt-get update && apt-get install -y --no-install-recommends libx11-6 && rm -rf /var/lib/apt/lists/*
COPY adapters/land_use/runtime.lock.txt /opt/requirements.txt
RUN python -m pip install --no-cache-dir -r /opt/requirements.txt && python -m pip check
RUN --mount=type=bind,from=ep_release,source=ep.tar.gz,target=/tmp/ep.tar.gz \
    echo "e454fecd0f40be2e7ad8b574722b58ef8b9adc15aadfa31716f1c70a93ced4da  /tmp/ep.tar.gz" | sha256sum -c - && \
    mkdir /opt/ep && tar -xzf /tmp/ep.tar.gz --strip-components=1 -C /opt/ep --wildcards \
    '*/energyplus-25.2.0' '*/libenergyplusapi.so.25.2.0' '*/libpython3.12.so.1.0' \
    '*/Energy+.idd' '*/Energy+.schema.epJSON' '*/LICENSE.txt' '*/PythonLicense.txt' \
    '*/ExampleFiles/RefBldgSmallOfficeNew2004_Chicago.idf' \
    '*/WeatherData/USA_IL_Chicago-OHare.Intl.AP.725300_TMY3.epw' && \
    ln -s libenergyplusapi.so.25.2.0 /opt/ep/libenergyplusapi.so && /opt/ep/energyplus-25.2.0 --version
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY urban_mcp_office ./urban_mcp_office
USER 65532:65532
ENTRYPOINT ["python", "-m", "urban_mcp_office"]
CMD ["test"]
