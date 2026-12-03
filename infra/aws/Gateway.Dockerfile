FROM node:24-alpine AS build

WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/index.html frontend/vite.config.js frontend/tsconfig.json ./
COPY frontend/src ./src
RUN npm run build

FROM caddy:2.11.7-alpine
COPY infra/aws/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
COPY frontend/src/features/voice/models/LICENSE-Apache-2.0.txt frontend/src/features/voice/models/README.md /srv/licenses/efficientdet-lite0/
