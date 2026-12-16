#!/bin/sh
# Download Ubuntu packages into a new private directory. No system installation.
set -eu
test -r /etc/os-release && grep -q '^ID=ubuntu$' /etc/os-release || {
  echo 'Ubuntu is required' >&2; exit 1;
}
root=$(mktemp -d /var/tmp/axx-spaces-x11-XXXXXXXX)
mkdir -p "$root/debs/partial" "$root/root"
chmod 755 "$root" "$root/debs" "$root/root"
echo "Runtime directory: $root" >&2
apt-get -y --download-only --no-install-recommends --no-upgrade \
  -o "Dir::Cache::archives=$root/debs/" install xvfb x11-utils x11-xkb-utils xfonts-base xdotool xterm openbox mousepad libglib2.0-bin \
  >&2
for package in "$root"/debs/*.deb; do
  test -f "$package" || { echo 'No packages downloaded' >&2; exit 1; }
  dpkg-deb -x "$package" "$root/root"
done
compiler="$root/root/usr/bin/glib-compile-schemas"
if [ ! -x "$compiler" ]; then compiler=$(command -v glib-compile-schemas); fi
LD_LIBRARY_PATH="$root/root/usr/lib/x86_64-linux-gnu" "$compiler" "$root/root/usr/share/glib-2.0/schemas"
(cd "$root/debs" && sha256sum ./*.deb) > "$root/packages.sha256"
printf '%s\n' "$root"
