#!/usr/bin/env bash
# Construye la imagen de Oscar OS (USB en vivo + instalador) con archiso, sobre Arch Linux.
#
#   bash iso/construir.sh              en un Arch con archiso y base-devel (pide sudo para mkarchiso)
#   OSCAR_CONSTRUCTOR=usuario bash iso/construir.sh
#                                      como root (por ejemplo en CI): makepkg no puede ejecutarse como
#                                      root, así que el paquete se construye con ese usuario
#
# Cómo funciona (sin depender de los detalles internos del perfil, que cambian con cada versión
# de archiso):
#   1. empaqueta Oscar OS (packaging/arch/PKGBUILD) y crea un repositorio local «oscar»;
#   2. copia el perfil oficial «releng» que trae archiso instalado y solo le AÑADE cosas:
#      paquetes (iso/paquetes.x86_64), archivos del sistema en vivo (iso/airootfs), el repositorio
#      «oscar» (dentro de la imagen, para que el instalador pueda instalar Oscar OS) y el nombre;
#   3. cambia la red de releng (systemd-networkd + iwd) por NetworkManager, y el inicio en tty1
#      por greetd con la pantalla de Oscar;
#   4. llama a mkarchiso. La imagen queda en ./salida/.
#
# NOTA: escrito sin poder ejecutarlo (en Windows); ver docs/IMAGEN-INSTALABLE.md.
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")/.."
root="$PWD"
die() { printf 'construir.sh: %s\n' "$*" >&2; exit 1; }
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

[[ -f /etc/arch-release ]] || die "la imagen se construye en Arch Linux (o en el contenedor archlinux:latest)"
command -v mkarchiso >/dev/null 2>&1 || die "falta archiso: sudo pacman -S archiso"
command -v makepkg >/dev/null 2>&1 || die "falta base-devel: sudo pacman -S base-devel"
releng=/usr/share/archiso/configs/releng
[[ -d $releng ]] || die "no encuentro el perfil $releng (¿archiso instalado?)"

work="${OSCAR_ISO_TRABAJO:-/tmp/oscar-iso}"
out="$root/salida"
[[ "$work" =~ ^/[A-Za-z0-9._/-]+$ && "$work" != / ]] || die "OSCAR_ISO_TRABAJO no válido"

if [[ $EUID -eq 0 ]]; then
  builder="${OSCAR_CONSTRUCTOR:-}"
  [[ "$builder" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] && id "$builder" >/dev/null 2>&1 \
    || die "como root, indica un usuario normal para makepkg: OSCAR_CONSTRUCTOR=usuario"
  as_builder() { runuser -u "$builder" -- "$@"; }
  sudo_() { "$@"; }
else
  as_builder() { "$@"; }
  sudo_() { sudo "$@"; }
fi

say "1/4 Paquete de Oscar OS"
sudo_ rm -rf "$work"
mkdir -p "$work/repo" "$out"
rm -f packaging/arch/oscar-os-*.pkg.tar.*
if [[ $EUID -eq 0 ]]; then chown -R "$builder" packaging/arch; fi
(cd packaging/arch && as_builder makepkg -f --nodeps --noconfirm)
cp packaging/arch/oscar-os-*.pkg.tar.zst "$work/repo/"
repo-add "$work/repo/oscar.db.tar.gz" "$work/repo/"oscar-os-*.pkg.tar.zst

say "2/4 Perfil de archiso (releng + Oscar OS)"
p="$work/perfil"
cp -r "$releng" "$p"
cat iso/paquetes.x86_64 | sed '/^#/d;/^$/d' >>"$p/packages.x86_64"
# repositorio «oscar» para construir la imagen…
printf '\n[oscar]\nSigLevel = Optional TrustAll\nServer = file://%s\n' "$work/repo" >>"$p/pacman.conf"
cp -r iso/airootfs/. "$p/airootfs/"
# …y dentro de la imagen, para que archinstall instale Oscar OS en el disco
mkdir -p "$p/airootfs/opt/oscar-repo" "$p/airootfs/etc"
cp "$work/repo/"* "$p/airootfs/opt/oscar-repo/"
sed '/^\[oscar\]/,$d' "$p/pacman.conf" >"$p/airootfs/etc/pacman.conf"
printf '\n[oscar]\nSigLevel = Optional TrustAll\nServer = file:///opt/oscar-repo\n' >>"$p/airootfs/etc/pacman.conf"

say "3/4 Servicios del sistema en vivo"
wants="$p/airootfs/etc/systemd/system/multi-user.target.wants"
mkdir -p "$wants"
rm -f "$wants/iwd.service" "$wants/systemd-networkd.service" "$p/airootfs/etc/systemd/system/getty@tty1.service.d/autologin.conf"
ln -sf /usr/lib/systemd/system/NetworkManager.service "$wants/NetworkManager.service"
ln -sf /usr/lib/systemd/system/bluetooth.service "$wants/bluetooth.service"
ln -sf /etc/systemd/system/oscar-live.service "$wants/oscar-live.service"
ln -sf /usr/lib/systemd/system/greetd.service "$p/airootfs/etc/systemd/system/display-manager.service"
# nombre, etiqueta y permisos de los scripts añadidos
sed -i -e 's/^iso_name=.*/iso_name="oscar-os"/' \
       -e 's/^iso_label=.*/iso_label="OSCAR_$(date +%Y%m)"/' \
       -e 's/^iso_publisher=.*/iso_publisher="Oscar OS"/' \
       -e 's/^iso_application=.*/iso_application="Oscar OS en vivo e instalador"/' \
       -e 's|^file_permissions=(|file_permissions=(\n  ["/usr/local/bin/oscar-live-setup"]="0:0:755"\n  ["/usr/local/bin/oscar-instalar"]="0:0:755"|' \
       "$p/profiledef.sh"
grep -q 'oscar-live-setup' "$p/profiledef.sh" || die "no se pudo añadir file_permissions a profiledef.sh"
# logo de Oscar en el menú de arranque BIOS (syslinux) y nombre en las entradas
[[ -f "$p/syslinux/splash.png" ]] && cp iso/syslinux-splash.png "$p/syslinux/splash.png"
grep -rl 'Arch Linux install medium' "$p/syslinux" "$p/efiboot" "$p/grub" 2>/dev/null \
  | xargs -r sed -i 's/Arch Linux install medium/Oscar OS (basado en Arch Linux)/g'

say "4/4 mkarchiso (tarda: descarga y comprime unos 2 GB)"
sudo_ mkarchiso -v -w "$work/trabajo" -o "$out" "$p"
ls -lh "$out"/*.iso
echo "Lista. Grábala en un USB con balenaEtcher, Rufus (modo DD) o: sudo dd if=IMAGEN of=/dev/sdX bs=4M status=progress"
