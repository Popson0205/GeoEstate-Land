# One service: the React web app and the FastAPI API in one image (Railway builds this from the repo root).
# The API is served under /api and the web app at /.

# ---- 1. build the web app ----
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_API_URL=/api
RUN npm run build

# ---- 2. DWG support: LibreDWG's dwg2dxf, so surveyors can send plans as DWG ----
# Built on its own and allowed to fail: if it does not build, the app still builds and asks surveyors for DXF instead.
FROM python:3.12-slim AS dwg
RUN mkdir -p /opt/dwg/bin
# Only the library and the one program are built (not the examples, tests or the other tools), one job at a time and then
# stripped: the full build needs more memory than a small server has, and takes much longer.
RUN (apt-get update && apt-get install -y --no-install-recommends build-essential curl xz-utils ca-certificates \
 && curl -fsSL -o /tmp/l.tar.xz https://github.com/LibreDWG/libredwg/releases/download/0.13.3/libredwg-0.13.3.tar.xz \
 && echo "83f1f6e78a744777a481ff4520e4cef3f8ac4b2c1c25671077ca12fe81e8816e  /tmp/l.tar.xz" | sha256sum -c - \
 && tar -xJf /tmp/l.tar.xz -C /tmp && cd /tmp/libredwg-0.13.3 \
 && ./configure --disable-shared --enable-static --disable-bindings --disable-python --disable-werror \
 && make -C src -j1 && make -C programs -j1 dwg2dxf \
 && install -s -m 755 programs/dwg2dxf /opt/dwg/bin/dwg2dxf && /opt/dwg/bin/dwg2dxf --version) > /tmp/dwg-build.log 2>&1 \
 || (echo "DWG support was not built:"; tail -15 /tmp/dwg-build.log)

# ---- 3. the API, serving the built web app ----
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install -r requirements.txt
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY --from=web /web/dist ./web
COPY --from=dwg /opt/dwg/bin /opt/dwg/bin
ENV PATH=/opt/dwg/bin:$PATH API_PREFIX=/api WEB_DIR=/srv/web ENV=prod
RUN useradd -m land && chown -R land /srv
USER land
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD curl -fs http://localhost:${PORT:-8000}/api/health || exit 1
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
