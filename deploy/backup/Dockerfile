FROM postgres:16-alpine
RUN apk add --no-cache age
COPY backup.sh /backup.sh
USER 10001:10001
ENTRYPOINT ["/bin/sh", "/backup.sh"]
