#!/usr/bin/env bash
# Instalador de Oscar OS para Debian/Ubuntu, Fedora y Arch (y sus derivadas).
#
#   scripts/instalar.sh                    instala paquetes, Oscar OS y Flathub (enseña el plan y pregunta)
#   scripts/instalar.sh --solo-comprobar   solo dice qué hay y qué falta (no cambia nada)
#   scripts/instalar.sh --ayuda            todas las opciones
#
# Seguridad: los nombres de paquete salen de una lista fija del propio proyecto
# (python3 -m oscard.doctor --paquetes), se validan y se pasan como argumentos, sin eval
# ni shells intermedias. Las opciones solo aceptan valores conocidos. La contraseña de
# administrador (sudo) se pide solo para instalar paquetes y copiar los archivos de Oscar.
set -euo pipefail
# En Debian y Raspberry Pi OS greetd está en /usr/sbin, que no suele estar en el PATH de un usuario normal.
export PATH="$PATH:/usr/local/sbin:/usr/sbin:/sbin"

cd "$(dirname "$(readlink -f "$0")")/.."

usage() {
  cat <<'AYUDA'
Uso: scripts/instalar.sh [opciones]

  --sesion S        hyprland, cage, ambas o auto (por defecto: auto = Hyprland si tu
                    distribución lo tiene en sus repositorios; si no, la sesión con cage)
  --prefijo DIR     dónde instalar Oscar OS (por defecto /usr/local)
  --sin-paquetes    no instala paquetes de la distribución; solo copia Oscar OS
  --sin-flathub     no añade el repositorio Flathub para tu usuario
  --solo-comprobar  comprueba el sistema y termina (no instala nada)
  --desinstalar     quita los archivos de Oscar OS (los paquetes y tus ajustes se quedan)
  --pantalla-de-inicio
                    además, usa la pantalla de inicio de sesión de Oscar (greetd) en lugar
                    de la de tu distribución, con el llavero desbloqueado al entrar. Guarda
                    copia de lo que cambia; se deshace con --quitar-pantalla-de-inicio
  --quitar-pantalla-de-inicio
                    vuelve a la pantalla de inicio que tenías antes
  -s, --si          no pregunta (pasa -y al gestor de paquetes)
  -h, --ayuda       esta ayuda

Ejecútalo con tu usuario normal, sin sudo: pedirá la contraseña cuando haga falta.
AYUDA
}

die() { printf 'instalar.sh: %s\n' "$*" >&2; exit 1; }
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

session="auto"; prefix="/usr/local"; with_packages=1; with_flathub=1; only_check=0; uninstall=0; assume_yes=0
greeter=0; remove_greeter=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sesion|--prefijo)
      [[ $# -ge 2 ]] || die "$1 necesita un valor (mira --ayuda)"
      if [[ $1 == --sesion ]]; then session="$2"; else prefix="$2"; fi
      shift 2 ;;
    --sesion=*) session="${1#*=}"; shift ;;
    --prefijo=*) prefix="${1#*=}"; shift ;;
    --sin-paquetes) with_packages=0; shift ;;
    --sin-flathub) with_flathub=0; shift ;;
    --solo-comprobar) only_check=1; shift ;;
    --desinstalar) uninstall=1; shift ;;
    --pantalla-de-inicio) greeter=1; shift ;;
    --quitar-pantalla-de-inicio) remove_greeter=1; shift ;;
    -s|--si) assume_yes=1; shift ;;
    -h|--ayuda|--help) usage; exit 0 ;;
    *) die "opción desconocida: $1 (mira --ayuda)" ;;
  esac
done
case "$session" in auto|hyprland|cage|ambas) ;; *) die "--sesion: usa hyprland, cage, ambas o auto" ;; esac
[[ "$prefix" =~ ^/[A-Za-z0-9._/-]*$ && "$prefix" != *..* ]] || die "--prefijo: escribe una ruta absoluta sin espacios ni «..»"
[[ "$(uname -s)" == Linux ]] || die "Oscar OS se instala en Linux"
[[ $EUID -ne 0 ]] || die "ejecútalo con tu usuario normal, sin sudo: pedirá la contraseña solo cuando haga falta"

SESSIONDIR=/usr/share/wayland-sessions   # la carpeta que leen GDM, SDDM y compañía
doctor() { python3 -m oscard.doctor "$@"; }

if (( only_check )); then
  command -v python3 >/dev/null 2>&1 || die "falta python3"
  doctor; exit $?
fi
command -v sudo >/dev/null 2>&1 || die "falta sudo (instálalo o ejecuta los pasos de docs/PRUEBA-EN-LINUX.md a mano)"

GREETD_CONF=/etc/greetd/config.toml
DM_FILE=/etc/greetd/.gestor-anterior

# Pantalla de inicio de Oscar con greetd. Lo que se cambia queda con copia «.antes-de-oscar»
# (lo hace session/oscar-configurar-inicio, el mismo que usa el instalador de la imagen).
setup_greeter() {
  command -v greetd >/dev/null 2>&1 || die "falta greetd (ejecuta el instalador sin --sin-paquetes)"
  command -v cage >/dev/null 2>&1 || die "falta cage (la pantalla de inicio se dibuja dentro de cage)"
  local dm
  say "Pantalla de inicio de Oscar (greetd)…"
  sudo "$prefix/lib/oscar-os/session/oscar-configurar-inicio" "$prefix/bin/oscar-greeter-session"
  dm="$(systemctl show -p Id --value display-manager.service 2>/dev/null || true)"
  if [[ -n $dm && $dm != greetd.service ]]; then
    [[ "$dm" =~ ^[A-Za-z0-9@._-]+\.service$ ]] || die "no reconozco el gestor de sesiones actual: $dm"
    echo "$dm" | sudo tee "$DM_FILE" >/dev/null
    echo "  Se desactiva $dm (se puede volver a él con --quitar-pantalla-de-inicio)."
    sudo systemctl disable "$dm"
  fi
  sudo systemctl enable greetd.service
  echo "  Lista: la verás al reiniciar el equipo. No se activa ahora para no cerrar tu sesión."
}

undo_greeter() {
  say "Volviendo a la pantalla de inicio anterior…"
  [[ -f $GREETD_CONF.antes-de-oscar ]] && sudo mv -f "$GREETD_CONF.antes-de-oscar" "$GREETD_CONF"
  [[ -f /etc/pam.d/greetd.antes-de-oscar ]] && sudo mv -f /etc/pam.d/greetd.antes-de-oscar /etc/pam.d/greetd
  sudo systemctl disable greetd.service 2>/dev/null || true
  if [[ -f $DM_FILE ]]; then
    local dm
    dm="$(head -n1 "$DM_FILE")"
    [[ "$dm" =~ ^[A-Za-z0-9@._-]+\.service$ ]] || die "contenido no válido en $DM_FILE"
    sudo systemctl enable "$dm"
    sudo rm -f "$DM_FILE"
    echo "Hecho: al reiniciar volverás a $dm."
  else
    echo "No había otro gestor guardado: activa el tuyo (por ejemplo «sudo systemctl enable gdm») antes de reiniciar."
  fi
}

if (( remove_greeter )); then
  undo_greeter
  exit 0
fi

if (( uninstall )); then
  command -v make >/dev/null 2>&1 || die "falta make"
  say "Quitando Oscar OS de $prefix…"
  sudo make uninstall PREFIX="$prefix" SESSIONDIR="$SESSIONDIR"
  echo "Hecho. Tus ajustes siguen en ~/.config/oscar-os y los paquetes de la distribución no se han tocado."
  exit 0
fi

# --- distribución ---------------------------------------------------------------------
os_release="${OSCAR_OS_RELEASE:-/etc/os-release}"   # la variable solo sirve para las pruebas
osr() { sed -n "s/^$1=//p" "$os_release" 2>/dev/null | head -n1 | tr -d "\"'"; }
family=""
for word in $(osr ID) $(osr ID_LIKE); do
  case "$word" in
    debian|ubuntu) family=debian ;;
    fedora|rhel|centos) family=fedora ;;
    arch|archlinux|manjaro|endeavouros|cachyos) family=arch ;;
  esac
  [[ -n "$family" ]] && break
done
pretty="$(osr PRETTY_NAME)"

installed() {
  case "$family" in
    debian) dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q "install ok installed" ;;
    fedora) rpm -q "$1" >/dev/null 2>&1 ;;
    arch) pacman -Qi "$1" >/dev/null 2>&1 ;;
  esac
}
available() {
  case "$family" in
    debian) apt-cache show --no-all-versions "$1" >/dev/null 2>&1 ;;
    fedora) dnf -q info "$1" >/dev/null 2>&1 ;;
    arch) pacman -Si "$1" >/dev/null 2>&1 ;;
  esac
}

to_install=(); unavailable=(); already=0
if (( with_packages )); then
  [[ -n "$family" ]] || die "no reconozco tu distribución (${pretty:-desconocida}). Instala los paquetes a mano (docs/PRUEBA-EN-LINUX.md) y usa --sin-paquetes"
  say "Oscar OS — instalación en ${pretty:-Linux} (familia $family)"
  if [[ $family == debian ]]; then
    echo "Actualizando la lista de paquetes (sudo apt-get update)…"
    sudo apt-get update -qq
  elif [[ $family == arch ]]; then
    echo "Consejo: si hace tiempo que no actualizas, ejecuta antes «sudo pacman -Syu»."
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Instalando python3, necesario para el resto…"
    case "$family" in
      debian) sudo apt-get install -y python3 ;;
      fedora) sudo dnf install -y python3 ;;
      arch) sudo pacman -S --needed --noconfirm python ;;
    esac
  fi

  if [[ $session == auto ]]; then
    if installed hyprland || available hyprland; then session=hyprland
    else
      session=cage
      echo "Hyprland no está en los repositorios de tu distribución: instalo la sesión clásica (cage)."
      echo "Si instalas Hyprland por tu cuenta, vuelve a ejecutar este script con --sesion hyprland."
    fi
  fi
  groups="base"
  case "$session" in hyprland) groups+=",hyprland" ;; cage) groups+=",cage" ;; ambas) groups+=",hyprland,cage" ;; esac
  groups+=",dispositivos,escritorio,sistema,tienda,fuentes"
  (( greeter )) && groups+=",inicio"

  mapfile -t wanted < <(doctor --paquetes "$family" --grupos "$groups")
  [[ ${#wanted[@]} -gt 0 ]] || die "no se pudo obtener la lista de paquetes"
  for line in "${wanted[@]}"; do
    line="${line%$'\r'}"
    IFS='|' read -r -a alts <<< "$line"
    for alt in "${alts[@]}"; do
      [[ "$alt" =~ ^[A-Za-z0-9][A-Za-z0-9+._-]*$ ]] || die "nombre de paquete no válido en la lista: $alt"
    done
    done_line=0
    for alt in "${alts[@]}"; do
      if installed "$alt"; then already=$((already + 1)); done_line=1; break; fi
    done
    (( done_line )) && continue
    for alt in "${alts[@]}"; do
      if available "$alt"; then to_install+=("$alt"); done_line=1; break; fi
    done
    (( done_line )) || unavailable+=("${line//|/ o }")
  done
else
  [[ $session == auto ]] && session=hyprland
fi

# --- plan ---------------------------------------------------------------------------------
say "Plan"
echo "  Sesión:            $session"
if (( with_packages )); then
  echo "  Paquetes nuevos:   ${#to_install[@]}${to_install[*]:+ (${to_install[*]})}"
  echo "  Ya instalados:     $already"
  if [[ ${#unavailable[@]} -gt 0 ]]; then
    echo "  No están en tus repositorios: ${unavailable[*]}"
    echo "    (Oscar funciona sin ellos, con menos funciones: la comprobación final dice cuáles)"
  fi
fi
echo "  Oscar OS en:       $prefix/lib/oscar-os (órdenes en $prefix/bin, sesiones en $SESSIONDIR)"
(( with_flathub )) && echo "  Flathub:           se añade para tu usuario (si Flatpak está instalado)"
(( greeter )) && echo "  Pantalla de inicio: la de Oscar (greetd); se desactiva la actual y se guarda copia para volver"
if (( ! assume_yes )); then
  read -r -p "¿Continuar? [s/N] " answer
  [[ "$answer" =~ ^[sSyY]$ ]] || { echo "Cancelado: no se ha cambiado nada."; exit 1; }
fi

# --- instalar -----------------------------------------------------------------------------
if (( with_packages )) && [[ ${#to_install[@]} -gt 0 ]]; then
  say "Instalando paquetes…"
  yes=(); (( assume_yes )) && yes=(-y)
  case "$family" in
    debian) sudo apt-get install "${yes[@]}" "${to_install[@]}" ;;
    fedora) sudo dnf install "${yes[@]}" "${to_install[@]}" ;;
    arch) if (( assume_yes )); then sudo pacman -S --needed --noconfirm "${to_install[@]}"
          else sudo pacman -S --needed "${to_install[@]}"; fi ;;
  esac
fi

command -v make >/dev/null 2>&1 || die "falta make (instálalo o quita --sin-paquetes)"
say "Copiando Oscar OS…"
sudo make install PREFIX="$prefix" SESSIONDIR="$SESSIONDIR"

if (( with_flathub )); then
  if command -v flatpak >/dev/null 2>&1; then
    say "Añadiendo Flathub para tu usuario…"
    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
  else
    echo "Flatpak no está instalado: la tienda solo podrá explorar Flathub."
  fi
fi

(( greeter )) && setup_greeter

say "Comprobación final"
doctor || true
cat <<FIN

Listo. Cierra la sesión y, en la pantalla de inicio de sesión, elige «Oscar OS (Hyprland)»
(o «Oscar OS» para la sesión clásica) en el menú de sesiones antes de escribir la contraseña.
Lista de pruebas recomendadas: docs/PRUEBA-EN-LINUX.md
FIN
