FROM node:22.23.4-alpine@sha256:fe4f6d74e20370acb04ad889077d14d0f64a9c8ea6a42bc60cddf1e844699914 AS build
WORKDIR /ui
COPY package.json package-lock.json ./
RUN npm config set maxsockets 1 \
 && npm config set fetch-retries 4 \
 && npm config set fetch-retry-mintimeout 1000 \
 && npm config set fetch-retry-maxtimeout 8000 \
 && for attempt in 1 2 3; do npm ci --no-audit --no-fund --prefer-offline && exit 0; sleep $((attempt * 3)); done; exit 1
COPY . .
RUN (sha256sum package.json package-lock.json index.html vite.config.ts tsconfig*.json nginx.conf; find src public -type f -print0 | sort -z | xargs -0 sha256sum) > /ui/source-fingerprint.txt
RUN npm run build
RUN find dist -type f -print0 | sort -z | xargs -0 sha256sum > /ui/dist-fingerprint.txt
FROM nginx:1.30.8-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3
RUN apk add --no-cache --upgrade 'busybox=1.37.0-r32' 'busybox-binsh=1.37.0-r32' 'brotli-libs>=1.2.1-r0' 'curl>=8.23.0-r0' 'libcurl>=8.23.0-r0' 'libexpat>=2.10.0-r0' 'libxslt>=1.1.43-r4' 'libcrypto3>=3.5.9-r1' 'libssl3>=3.5.9-r1'
ENV OIDC_CONNECT_ORIGINS=http://localhost:8180 NGINX_DNS_RESOLVER=127.0.0.11 NGINX_ENVSUBST_FILTER=^(OIDC_CONNECT_ORIGINS|NGINX_DNS_RESOLVER)$
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /ui/dist /usr/share/nginx/html
COPY --from=build /ui/source-fingerprint.txt /etc/deepresearch/source-fingerprint.txt
COPY --from=build /ui/dist-fingerprint.txt /etc/deepresearch/dist-fingerprint.txt
EXPOSE 80
