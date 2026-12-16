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
  -o "Dir::Cache::archives=$root/debs/" install xvfb x11-utils x11-xkb-utils xfonts-base xdotool xterm openbox \
  >&2
for package in "$root"/debs/*.deb; do
  test -f "$package" || { echo 'No packages downloaded' >&2; exit 1; }
  dpkg-deb -x "$package" "$root/root"
done
(cd "$root/debs" && sha256sum ./*.deb) > "$root/packages.sha256"
printf '%s\n' "$root"
