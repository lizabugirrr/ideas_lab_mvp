# Один контейнер: Next.js (публічний порт $PORT) + FastAPI (127.0.0.1:8000, лише всередині).
# Next.js проксіює /api/* на FastAPI, тож назовні відкритий лише один порт.

FROM node:22-bookworm-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build \
 && cp -r .next/static .next/standalone/.next/static \
 && if [ -d public ]; then cp -r public .next/standalone/public; fi

FROM node:22-bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN python3 -m venv /venv && /venv/bin/pip install --no-cache-dir -e '.[web]'
COPY data/materials.json data/materials.json
COPY --from=web /app/frontend/.next/standalone ./web
COPY deploy/start.sh ./start.sh

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    LASER_DB_URL=sqlite:////data/laser.db
EXPOSE 3000
CMD ["bash", "/app/start.sh"]
