# Imagen instalable de Oscar OS (USB en vivo + instalador)

> **Estado:** preparada, **ni construida ni probada**. Se escribió en Windows, donde no se puede
> ejecutar archiso. Este documento dice cómo construirla y qué comprobar la primera vez.

## Qué es

Una imagen `.iso` basada en Arch Linux (con [archiso](https://wiki.archlinux.org/title/Archiso),
la herramienta oficial) que:

1. **arranca Oscar OS desde un USB** sin tocar el disco: entra sola como el usuario `oscar` en la
   sesión «Oscar OS (Hyprland)» y se puede probar todo;
2. trae en el dock **«Instalar Oscar OS»**, que abre `archinstall` (el instalador oficial de Arch)
   con los paquetes y servicios de Oscar ya elegidos. Tú eliges disco, idioma, zona horaria,
   usuario y contraseña;
3. deja el sistema instalado con la **pantalla de inicio de Oscar** (greetd), el llavero que se
   desbloquea al entrar, NetworkManager, Bluetooth y Flathub.

Se basa en Arch porque es donde están todas las piezas de Oscar (Hyprland, hyprlock, hypridle,
hyprsunset, cliphist…) en los repositorios oficiales.

## Construirla

Hace falta un **Arch Linux** (un PC, una máquina virtual o el contenedor `archlinux:latest`) con
unos 15 GB libres:

```bash
sudo pacman -S --needed archiso base-devel git
bash iso/construir.sh            # pide la contraseña de sudo para mkarchiso
```

La imagen queda en `salida/oscar-os-AAAA.MM.DD-x86_64.iso`.

**Sin un Arch a mano:** el repositorio incluye `.github/workflows/imagen.yml`. En GitHub,
pestaña *Actions* → «Imagen de Oscar OS» → *Run workflow* (tarda entre 30 y 60 minutos). Al
terminar, la imagen aparece en *Releases* («Oscar OS — imagen N»), con su suma `.sha256`. Se
publica ahí y no como *artifact* porque en un repositorio privado el plan gratuito solo guarda
500 MB de artifacts. Si la imagen pasa de 2 GB, viene en partes que hay que unir (lo explican
las notas de la release).

### Qué hace `iso/construir.sh`

1. Empaqueta Oscar OS con `packaging/arch/PKGBUILD` (`makepkg`) y crea un repositorio local
   `oscar` con `repo-add`.
2. Copia el perfil oficial **`releng`** que trae el archiso instalado y solo le **añade** cosas,
   para no depender de sus detalles internos (que cambian con cada versión):
   - `iso/paquetes.x86_64` → al final de `packages.x86_64` (el paquete `oscar-os` arrastra
     Hyprland, PipeWire, NetworkManager, Flatpak, greetd…);
   - `iso/airootfs/` → archivos del sistema en vivo (greetd, el usuario `oscar`, el instalador);
   - el repositorio `oscar` para construir y, dentro de la imagen, en `/opt/oscar-repo` para
     que archinstall pueda instalar Oscar OS en el disco;
   - `iso_name`, `iso_label`, `iso_publisher` e `iso_application` en `profiledef.sh`, y permisos
     de los dos scripts añadidos en `file_permissions`.
3. Cambia la red de releng (systemd-networkd + iwd) por NetworkManager, quita el inicio
   automático en tty1 de releng y activa greetd.
4. Pone el logo de Oscar en el menú de arranque BIOS (`syslinux/splash.png`, 640×480) y cambia
   «Arch Linux install medium» por «Oscar OS (basado en Arch Linux)» donde aparezca.
5. Ejecuta `mkarchiso -v -w … -o salida …`.

## Grabarla en un USB

- **Windows:** [balenaEtcher](https://etcher.balena.io/) o Rufus (en Rufus, elige el modo **DD**).
- **Linux:** `sudo dd if=salida/oscar-os-….iso of=/dev/sdX bs=4M status=progress oflag=sync`
  (cambia `sdX` por tu USB: **se borra entero**).

Arranca el PC desde el USB (tecla de menú de arranque: F12, F11, Esc u Opción según el equipo).

## Instalar

En la sesión en vivo, pulsa **«Instalar Oscar OS»** en el dock. Se abre un terminal con
`archinstall --config /usr/share/oscar-os-live/archinstall.json`, que ya incluye:

- `packages`: `oscar-os`, `cliphist`, `playerctl`, `networkmanager-openvpn`;
- `custom_commands` (se ejecutan dentro del sistema instalado): activar NetworkManager,
  Bluetooth y greetd, configurar la pantalla de inicio de Oscar
  (`oscar-configurar-inicio`) y añadir Flathub.

En «Profile» deja **Minimal**: el escritorio lo pone Oscar OS. Al terminar, reinicia y quita el USB.

## Qué comprobar la primera vez

- [ ] `iso/construir.sh` termina y la imagen arranca por BIOS y por UEFI (con Secure Boot
      desactivado: la imagen no está firmada).
- [ ] La sesión en vivo entra sola en «Oscar OS (Hyprland)» y no se bloquea la pantalla
      (el usuario en vivo no tiene contraseña; por eso el bloqueo automático está desactivado).
- [ ] Wi‑Fi con NetworkManager, sonido y Bluetooth en la sesión en vivo.
- [ ] «Instalar Oscar OS» abre archinstall con los paquetes de Oscar y la instalación encuentra
      el repositorio `oscar` (si archinstall no usara el `pacman.conf` del sistema en vivo,
      `oscar-os` no se encontraría: avísame con el mensaje de error).
- [ ] El sistema instalado arranca en la pantalla de inicio de Oscar, la contraseña funciona y
      el llavero queda desbloqueado.

## Lo que falta para una distribución «de verdad»

- **Repositorio propio firmado** para que Oscar OS se actualice con `pacman -Syu` (ahora el
  sistema instalado no conoce el repositorio `oscar`: las actualizaciones de Oscar tendrían que
  instalarse a mano con el paquete nuevo).
- **Instalador gráfico** (Calamares) en lugar de archinstall en un terminal.
- **Plymouth** con el logo durante el arranque del sistema instalado y firma para Secure Boot.
- Pruebas en hardware variado (Intel, AMD y NVIDIA; portátiles con batería y brillo).
