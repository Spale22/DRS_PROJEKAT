FROM node:24-alpine AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
ARG RUN_LINT=false
RUN if [ "$RUN_LINT" = "true" ]; then npm run lint; fi
RUN npm run build

FROM nginx:stable-alpine

ENV ENGINE_UPSTREAM=engine:8000 \
    NGINX_ENVSUBST_FILTER="^ENGINE_UPSTREAM$"

COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist/ /usr/share/nginx/html/
