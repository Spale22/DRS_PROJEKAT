FROM node:24-alpine AS dependencies

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

FROM dependencies AS build

COPY . .
ARG RUN_LINT=false
ARG RUN_TESTS=false
RUN if [ "$RUN_LINT" = "true" ]; then npm run lint; fi
RUN if [ "$RUN_TESTS" = "true" ]; then npm test; fi
RUN npm run build

FROM nginx:stable-alpine

ENV ENGINE_UPSTREAM=engine:8000 \
    NGINX_ENVSUBST_FILTER="^ENGINE_UPSTREAM$"

COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist/ /usr/share/nginx/html/
