FROM node:22-alpine AS build
WORKDIR /src/frontend
COPY frontend/package*.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
COPY ml/evaluation/day13.json /src/ml/evaluation/day13.json
ARG VITE_KEYCLOAK_URL=http://127.0.0.1:8180
RUN npm run build

FROM nginxinc/nginx-unprivileged:stable-alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/frontend/dist/ /usr/share/nginx/html/
USER 101:101
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=4s --retries=4 CMD wget -qO- http://127.0.0.1:8080/healthz || exit 1
