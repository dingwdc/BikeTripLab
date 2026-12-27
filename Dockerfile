FROM node:22-bookworm-slim AS ui
WORKDIR /opt/ui
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 BIKETRIP_HOME=/var/lib/biketrip
WORKDIR /opt/lab
COPY requirements*.txt ./
RUN python -m pip install --no-cache-dir -r requirements-mysql.txt && python -m pip check \
    && groupadd -r lab && useradd --system --gid lab --create-home lab \
    && mkdir -p /var/lib/biketrip && chown lab:lab /var/lib/biketrip
COPY biketriplab/ ./biketriplab/
COPY --from=ui /opt/ui/dist ./frontend/dist
USER lab
EXPOSE 8721
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8721/api/health',timeout=4)"]
CMD ["python","-m","biketriplab","serve","--host","0.0.0.0"]
