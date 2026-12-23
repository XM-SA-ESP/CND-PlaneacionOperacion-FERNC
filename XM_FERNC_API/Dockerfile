FROM python:3.12-slim

WORKDIR /app
COPY dist /app/dist/
COPY Manifest/ /app/Manifest/
COPY XM_FERNC_API/ /app/XM_FERNC_API/
COPY XM_FERNC_API.egg-info/ /app/XM_FERNC_API.egg-info/
COPY *.yml /app/
COPY *.md /app/
COPY *.py /app/
COPY *.ipynb /app/

# Create non-root user for security
RUN groupadd -g 1001 appgroup && \
    useradd -u 1001 -g appgroup -d /app -s /bin/sh appuser && \
    chown -R appuser:appgroup /app

USER appuser

# Credenciales del feed inyectadas en build time (--build-arg), nunca hardcodeadas en el Dockerfile
ARG SOLARLIB_FEED_USER
ARG SOLARLIB_FEED_TOKEN

# Instalar dependencias y biblioteca privada desde feed de Azure Artifacts
RUN pip install -r /app/XM_FERNC_API/requirements.txt && \
    pip install xm-solarlib==0.1.6 --index-url https://${SOLARLIB_FEED_USER}:${SOLARLIB_FEED_TOKEN}@pkgs.dev.azure.com/XM-Mercado/b41b22c4-616e-4744-a092-da2cc2d2b926/_packaging/XM-Feed-SOLARLIB/pypi/simple/ --verbose

CMD ["python", "-u", "main.py"]