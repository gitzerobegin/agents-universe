FROM node:20-slim AS builder
WORKDIR /build
COPY package*.json ./
RUN npm ci
COPY . .
ARG VITE_API_BASE_PATH=/agent
ARG VITE_BASE_PATH=/agent-web/
RUN npm run build

FROM nginx:1.25-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
# wget is provided by BusyBox in the nginx Alpine base image and remains
# available after switching to the unprivileged nginx user.
RUN rm -f /etc/nginx/conf.d/nginx.conf
COPY --from=builder /build/dist /usr/share/nginx/html
RUN sed -i \
        -e 's|^user .*;|# user directive is unnecessary for non-root nginx|' \
        -e 's|^pid .*;|pid /tmp/nginx.pid;|' \
        /etc/nginx/nginx.conf \
    && mkdir -p /tmp/nginx /var/cache/nginx \
    && chown -R 101:101 /tmp/nginx /var/cache/nginx /usr/share/nginx/html
USER 101:101
ENTRYPOINT []
EXPOSE 8080
CMD ["nginx", "-g", "daemon off;"]
