#!/usr/bin/env bash
# Se ejecuta DENTRO de la imagen de Raspberry Pi OS (chroot), como root, desde rpi/construir-rpi.sh.
#
# - Usuario «oscar» con contraseña «oscar» (al arrancar entra solo; se cambia con «passwd» en la
#   Terminal). Si la imagen trae un usuario 1000 provisional, se renombra.
# - Español: idioma es_ES.UTF-8 y teclado «es» (se cambian con «sudo raspi-config»).
# - Oscar OS con su propio instalador (scripts/instalar.sh): paquetes, sesión clásica y pantalla
#   de inicio de Oscar (greetd). El instalador no acepta root, así que lo ejecuta un usuario
#   temporal con sudo, que se borra al final.
# - greetd entra solo como «oscar» al arrancar (initial_session) y ocupa la consola 1.
# - Sin asistentes de primer arranque que pidan otro usuario.
set -euo pipefail

src=/tmp/oscar-os
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
group() { echo "::group::$*"; }
endgroup() { echo "::endgroup::"; }

group "Diagnóstico de la imagen base"
cat /etc/os-release
echo "Usuarios con UID >= 1000:"
awk -F: '$3 >= 1000 && $3 < 65534 {print "  " $1 " (" $3 ") " $6 " " $7}' /etc/passwd
echo "Arranque (/boot/firmware):"
ls /boot/firmware
echo "cmdline.txt: $(cat /boot/firmware/cmdline.txt 2>/dev/null || true)"
for f in /boot/firmware/user-data /boot/firmware/meta-data /boot/firmware/network-config /boot/firmware/userconf.txt; do
  [[ -f $f ]] && { echo "--- $f"; grep -v -i -E 'passw|psk' "$f" || true; }
done
ls /etc/cloud/cloud.cfg.d 2>/dev/null || echo "(sin cloud-init)"
for f in /etc/cloud/cloud.cfg.d/*.cfg; do
  [[ -f $f ]] && { echo "--- $f"; grep -v -E '^[[:space:]]*(#|$)' "$f" | grep -v -i -E 'passw|psk' || true; }
done
systemctl list-unit-files --state=enabled --no-pager 2>/dev/null | head -80 || true
endgroup

say "Usuario «oscar»"
first="$(awk -F: '$3 == 1000 {print $1}' /etc/passwd)"
if [[ -n $first && $first != oscar ]]; then
  echo "Renombro el usuario provisional «$first» (UID 1000)"
  usermod -l oscar -d /home/oscar -m "$first"
  if getent group "$first" >/dev/null; then groupmod -n oscar "$first"; fi
elif [[ -z $first ]]; then
  useradd -m -u 1000 -s /bin/bash oscar
fi
usermod -c "Oscar" -s /bin/bash oscar
echo 'oscar:oscar' | chpasswd
for g in adm dialout cdrom sudo audio video plugdev games users input render netdev spi i2c gpio lpadmin bluetooth; do
  if getent group "$g" >/dev/null; then usermod -aG "$g" oscar; fi
done
# Asistentes de primer arranque que pedirían crear otro usuario.
if compgen -G "/usr/lib/systemd/system/userconfig.service" >/dev/null || compgen -G "/lib/systemd/system/userconfig.service" >/dev/null; then
  systemctl mask userconfig.service
fi
if [[ -d /etc/cloud/cloud.cfg.d ]]; then
  # «zz-» para que se lea la última, después de 99_raspberry-pi.cfg: si no, aquella podría pedir el
  # usuario por defecto, y al crearlo Raspberry Pi OS renombra el usuario 1000 (rename-user).
  cat > /etc/cloud/cloud.cfg.d/zz-oscar-os.cfg <<'CFG'
# Oscar OS: el usuario «oscar» ya existe en la imagen; cloud-init no crea el usuario por defecto.
# (Si Raspberry Pi Imager añade usuarios propios en user-data, esos sí se crean.)
users: []
CFG
fi

say "Idioma y teclado"
if [[ -f /etc/locale.gen ]]; then
  sed -i 's/^# *\(es_ES\.UTF-8 UTF-8\)/\1/' /etc/locale.gen
  grep -q '^es_ES\.UTF-8 UTF-8' /etc/locale.gen || echo 'es_ES.UTF-8 UTF-8' >> /etc/locale.gen
  locale-gen
  update-locale LANG=es_ES.UTF-8
fi
if [[ -f /etc/default/keyboard ]]; then
  sed -i 's/^XKBLAYOUT=.*/XKBLAYOUT="es"/' /etc/default/keyboard
else
  printf 'XKBMODEL="pc105"\nXKBLAYOUT="es"\n' > /etc/default/keyboard
fi
echo oscar-os > /etc/hostname
if grep -q '^127\.0\.1\.1' /etc/hosts; then
  sed -i 's/^127\.0\.1\.1.*/127.0.1.1\toscar-os/' /etc/hosts
else
  printf '127.0.1.1\toscar-os\n' >> /etc/hosts
fi

say "Oscar OS con su instalador (sesión clásica y pantalla de inicio de Oscar)"
useradd -m -u 1999 -s /bin/bash constructor
printf 'constructor ALL=(ALL:ALL) NOPASSWD: ALL\nDefaults:constructor env_keep += "DEBIAN_FRONTEND"\n' \
  > /etc/sudoers.d/oscar-constructor
chmod 440 /etc/sudoers.d/oscar-constructor
chown -R constructor: "$src"
runuser -u constructor -- env HOME=/home/constructor DEBIAN_FRONTEND=noninteractive "PATH=$PATH" \
  bash "$src/scripts/instalar.sh" --si --sesion cage --pantalla-de-inicio --sin-flathub --prefijo /usr

say "Arranque: greetd entra solo como «oscar»; al cerrar sesión, la pantalla de inicio de Oscar"
conf=/etc/greetd/config.toml
[[ -f $conf ]] || { echo "falta $conf: el instalador no configuró greetd" >&2; exit 1; }
if ! grep -q '^\[initial_session\]' "$conf"; then
  cat >> "$conf" <<'TOML'

[initial_session]
command = "/usr/bin/oscar-session"
user = "oscar"
TOML
fi
cat "$conf"
systemctl enable greetd.service
systemctl mask getty@tty1.service    # greetd usa la consola 1
systemctl set-default graphical.target

say "Flathub para «oscar»"
runuser -u oscar -- env HOME=/home/oscar flatpak remote-add --user --if-not-exists flathub \
  https://dl.flathub.org/repo/flathub.flatpakrepo || echo "Aviso: no se pudo añadir Flathub (se puede añadir después)"

group "Comprobación (oscard.doctor)"
(cd /usr/lib/oscar-os && runuser -u oscar -- env HOME=/home/oscar python3 -m oscard.doctor) || true
endgroup

say "Limpieza"
userdel -r constructor 2>/dev/null || userdel constructor || true
rm -f /etc/sudoers.d/oscar-constructor
apt-get clean
rm -rf /var/lib/apt/lists/*
# Cada Raspberry Pi genera su propio identificador al arrancar por primera vez.
if [[ -f /etc/machine-id ]]; then : > /etc/machine-id; fi
rm -f /var/lib/dbus/machine-id
echo "Hecho."
