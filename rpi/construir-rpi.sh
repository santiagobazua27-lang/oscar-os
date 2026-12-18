#!/usr/bin/env bash
# Construye la imagen de Oscar OS para Raspberry Pi 5 (tarjeta SD), sobre Raspberry Pi OS Lite de 64 bits.
#
#   sudo bash rpi/construir-rpi.sh     en un Linux arm64 (por ejemplo, el ejecutor ubuntu-24.04-arm de GitHub)
#
# Cómo funciona:
#   1. descarga la última Raspberry Pi OS Lite (64 bits) y comprueba su SHA-256;
#   2. agranda la imagen y monta sus dos particiones (arranque FAT y sistema ext4);
#   3. entra en ella (chroot; sin emulación, porque el equipo también es arm64) y ejecuta
#      rpi/dentro-de-la-imagen.sh, que instala Oscar OS con scripts/instalar.sh (sesión clásica y
#      pantalla de inicio de Oscar), crea el usuario «oscar» y deja preparado el primer arranque;
#   4. deja a cero el espacio libre, desmonta y comprime: salida/oscar-os-rpi5-AAAA.MM.DD.img.xz.
#
# Por qué la sesión clásica: el Raspberry Pi 5 llega a OpenGL ES 3.1 y Hyprland pide 3.2.
# Variables: OSCAR_RPI_BASE (dirección de la imagen base), OSCAR_RPI_TRABAJO (carpeta de trabajo),
# OSCAR_RPI_ESPACIO (cuánto se agranda la imagen, p. ej. 3G).
# NOTA: escrito sin poder ejecutarlo (en Windows); ver docs/RASPBERRY-PI.md.
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")/.."
repo="$PWD"
die() { printf 'construir-rpi.sh: %s\n' "$*" >&2; exit 1; }
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

[[ $EUID -eq 0 ]] || die "hace falta root (monta la imagen y entra en ella): sudo bash rpi/construir-rpi.sh"
[[ "$(uname -m)" == aarch64 ]] || die "hace falta un equipo arm64 (aarch64): se entra en la imagen sin emulación"
for tool in curl xz parted losetup e2fsck resize2fs sha256sum chroot fstrim mountpoint tar; do
  command -v "$tool" >/dev/null 2>&1 || die "falta $tool"
done

base_url="${OSCAR_RPI_BASE:-https://downloads.raspberrypi.com/raspios_lite_arm64_latest}"
[[ "$base_url" =~ ^https://[A-Za-z0-9./_-]+$ ]] || die "OSCAR_RPI_BASE no válida"
work="${OSCAR_RPI_TRABAJO:-/tmp/oscar-rpi}"
[[ "$work" =~ ^/[A-Za-z0-9._/-]+$ && "$work" != / ]] || die "OSCAR_RPI_TRABAJO no válido"
grow="${OSCAR_RPI_ESPACIO:-3G}"
[[ "$grow" =~ ^[0-9]+[MG]$ ]] || die "OSCAR_RPI_ESPACIO no válido (por ejemplo, 3G)"
out="$repo/salida"
img="$work/oscar-rpi5.img"
mnt="$work/raiz"
loop=""
resolv_saved=""

cleanup() {
  set +e
  if mountpoint -q "$mnt"; then umount -R "$mnt"; fi
  if [[ -n $loop ]]; then losetup -d "$loop"; fi
}
trap cleanup EXIT

fsck_ok() {   # e2fsck devuelve 1 o 2 cuando corrige algo: eso no es un error
  local status=0
  e2fsck -fy "$1" || status=$?
  (( status <= 2 )) || die "e2fsck encontró errores que no pudo corregir en $1 (código $status)"
}

rm -rf "$work"
mkdir -p "$work" "$mnt" "$out"

say "1/4 Raspberry Pi OS Lite (64 bits)"
url="$(curl -fsSIL -o /dev/null -w '%{url_effective}' "$base_url")"
[[ "$url" =~ ^https://downloads\.raspberrypi\.com/[A-Za-z0-9./_-]+\.img\.xz$ ]] || die "dirección inesperada para la imagen base: $url"
echo "Imagen base: $url"
curl -fL --retry 3 -o "$work/base.img.xz" "$url"
curl -fsSL --retry 3 -o "$work/base.img.xz.sha256" "$url.sha256" || die "no se pudo descargar el SHA-256 de la imagen base"
expected="$(awk '{print $1; exit}' "$work/base.img.xz.sha256")"
[[ "$expected" =~ ^[0-9a-f]{64}$ ]] || die "el archivo SHA-256 de la imagen base no tiene el formato esperado"
echo "$expected  $work/base.img.xz" | sha256sum -c - || die "el SHA-256 de la imagen base no coincide"
xz -dc "$work/base.img.xz" > "$img"
rm -f "$work/base.img.xz"

say "2/4 Montar la imagen"
truncate -s "+$grow" "$img"
parted -s "$img" resizepart 2 100%
loop="$(losetup -P --show -f "$img")"
fsck_ok "${loop}p2"
resize2fs "${loop}p2"
mount "${loop}p2" "$mnt"
[[ -d "$mnt/boot/firmware" ]] || die "la imagen base no tiene /boot/firmware (¿no es Raspberry Pi OS Bookworm o posterior?)"
mount "${loop}p1" "$mnt/boot/firmware"
mount --bind /dev "$mnt/dev"
mount --bind /dev/pts "$mnt/dev/pts"
mount -t proc proc "$mnt/proc"
mount -t sysfs sysfs "$mnt/sys"
mount -t tmpfs tmpfs "$mnt/run"

# Red dentro de la imagen: el resolv.conf del equipo (se devuelve el original al terminar).
resolv="$mnt/etc/resolv.conf"
if [[ -e $resolv || -L $resolv ]]; then
  mv "$resolv" "$work/resolv.conf.original"
  resolv_saved=1
fi
dns=/run/systemd/resolve/resolv.conf
[[ -f $dns ]] || dns=/etc/resolv.conf
cp -L "$dns" "$resolv"
# Que los paquetes no intenten arrancar servicios dentro del chroot.
printf '#!/bin/sh\nexit 101\n' > "$mnt/usr/sbin/policy-rc.d"
chmod 755 "$mnt/usr/sbin/policy-rc.d"

install -d "$mnt/tmp/oscar-os"
tar -C "$repo" --exclude=./.git --exclude=./salida -cf - . | tar -C "$mnt/tmp/oscar-os" -xf -

say "3/4 Oscar OS dentro de la imagen"
chroot "$mnt" /usr/bin/env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  LANG=C.UTF-8 TERM=dumb bash /tmp/oscar-os/rpi/dentro-de-la-imagen.sh

rm -f "$mnt/usr/sbin/policy-rc.d"
rm -rf "$mnt/tmp/oscar-os"
rm -f "$resolv"
if [[ -n $resolv_saved ]]; then mv "$work/resolv.conf.original" "$resolv"; fi

say "4/4 Comprimir"
fstrim -v "$mnt/boot/firmware" || true   # el espacio libre queda a cero: se comprime mucho mejor
fstrim -v "$mnt" || true
umount -R "$mnt"
fsck_ok "${loop}p2"
losetup -d "$loop"
loop=""
name="oscar-os-rpi5-$(date +%Y.%m.%d).img"
xz -T0 -6 -c "$img" > "$out/$name.xz"
rm -f "$img"
ls -lh "$out"
echo "Lista: $out/$name.xz"
