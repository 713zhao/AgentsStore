FROM nginx:1.27-alpine

# Remove default nginx page
RUN rm -rf /usr/share/nginx/html/*

# Copy frontend assets
COPY . /usr/share/nginx/html/

# Rewrite all unknown paths to index.html for client-side routing
RUN printf 'server {\n    listen 80;\n    root /usr/share/nginx/html;\n    index pages/index.html;\n    location / {\n        try_files $uri $uri/ /pages/index.html;\n    }\n}\n' \
    > /etc/nginx/conf.d/default.conf

EXPOSE 80
