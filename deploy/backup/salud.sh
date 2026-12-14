#!/bin/sh
set -eu
cd /backups
ultimo=
for dir in [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]T[0-9][0-9][0-9][0-9][0-9][0-9]Z; do
    if [ -d "$dir" ] && [ ! -L "$dir" ]; then ultimo=$dir; fi
done
test -n "$ultimo"
cd "$ultimo"
for archivo in copia.ok SHA256SUMS db.dump.age media.tar.age; do
    test -f "$archivo"
    test ! -L "$archivo"
done
test -s db.dump.age
test -s media.tar.age
test -s SHA256SUMS
edad=$(($(date +%s) - $(stat -c %Y copia.ok)))
test "$edad" -ge 0
test "$edad" -lt 90000
