# Oscar OS para Raspberry Pi 5

> **Estado:** preparada el 18-12-2026, **sin probar en un Raspberry Pi**. La imagen se construye
> en GitHub Actions; lo que pase al arrancarla en el Pi todavía no se ha visto.

## Qué es

Una imagen para tarjeta SD (`oscar-os-rpi5-AAAA.MM.DD.img.xz`) basada en **Raspberry Pi OS Lite
de 64 bits**, el sistema oficial del Pi 5. Trae su núcleo, su firmware y sus controladores
gráficos, y encima Oscar OS instalado con su propio instalador (`scripts/instalar.sh`):

- la **sesión clásica** de Oscar OS (cage y Chromium a pantalla completa), con la barra superior,
  el dock, el centro de control, la barra de órdenes, el mosaico de ventanas del shell, la tienda
  Flatpak (con Flathub para el usuario), Archivos, Ajustes y Terminal;
- la **pantalla de inicio de Oscar** (greetd);
- idioma español (`es_ES.UTF-8`) y teclado español (`es`).

**Por qué no la sesión Hyprland:** la gráfica del Pi 5 (VideoCore VII, controlador V3D de Mesa)
llega a OpenGL ES 3.1, y Hyprland dibuja con OpenGL ES 3.2. Además, Raspberry Pi OS (Debian 13)
no trae Hyprland en sus repositorios. La sesión clásica sí usa la gráfica del Pi.

## Grabarla

1. Descarga `oscar-os-rpi5-….img.xz` de la página de Releases del proyecto (las imágenes del Pi
   se llaman «Oscar OS para Raspberry Pi 5»).
2. Abre **Raspberry Pi Imager**, elige «Raspberry Pi 5», y como sistema la opción de imagen
   propia («Use custom»), con el archivo `.img.xz`. Elige la tarjeta (16 GB o más; **se borra**).
3. Cuando pregunte si quieres aplicar la personalización del sistema, di **que no**: Oscar OS ya
   trae su usuario. (También sirve balenaEtcher.)

## Primer arranque

- La primera vez el sistema agranda su partición hasta llenar la tarjeta y se reinicia solo.
- Después entra solo en Oscar OS como **`oscar`**, y se abre el asistente de bienvenida (Wi‑Fi,
  apariencia…). La contraseña es **`oscar`**: hace falta para la pantalla de inicio (al cerrar
  sesión) y para tareas de administrador. **Cámbiala** con `passwd` en la Terminal.
- SSH está desactivado, como en Raspberry Pi OS.
- Para cambiar el teclado (por ejemplo, a latinoamericano), la zona horaria o el idioma:
  `sudo raspi-config` → *Localisation Options*, y reinicia. Oscar usa el teclado del sistema.

## Construirla

En GitHub: «Actions» → «Imagen de Oscar OS para Raspberry Pi 5» → «Run workflow»
(`.github/workflows/imagen-rpi.yml`). Usa un ejecutor **arm64**, gratis en repositorios públicos,
y publica en Releases sin marcarla como la última versión (ese enlace sigue siendo el de PC).

En un Linux arm64 propio (por ejemplo, otro Raspberry Pi con Raspberry Pi OS de 64 bits):

```bash
sudo apt-get install parted e2fsprogs xz-utils curl
sudo bash rpi/construir-rpi.sh      # deja la imagen en salida/
```

Qué hace `rpi/construir-rpi.sh`:

1. Descarga la última Raspberry Pi OS Lite (64 bits) y comprueba su SHA-256.
2. Agranda la imagen 3 GB, monta sus particiones y entra en ella (chroot, sin emulación).
3. Dentro, `rpi/dentro-de-la-imagen.sh`: crea el usuario `oscar` (renombra el provisional si lo
   hay), pone español, instala Oscar OS con `scripts/instalar.sh --sesion cage
   --pantalla-de-inicio --prefijo /usr`, hace que greetd entre solo como `oscar` y ocupe la
   consola 1, desactiva los asistentes de primer arranque que pedirían otro usuario, añade
   Flathub y deja el registro de `python3 -m oscard.doctor` en la salida de la construcción.
4. Pone a cero el espacio libre y comprime con `xz`.

## Qué comprobar la primera vez

- [ ] Arranca, agranda la partición, se reinicia y entra solo en Oscar OS.
- [ ] La pantalla se ve a la resolución del monitor, en una y en dos pantallas HDMI.
- [ ] Wi‑Fi y Bluetooth desde el centro de control; sonido por HDMI o por un altavoz Bluetooth.
- [ ] La tienda instala una app de Flathub que tenga versión para ARM (aarch64). Las que solo
      existen para PC no se pueden instalar en el Pi, y la tienda debe decirlo.
- [ ] Al cerrar sesión aparece la pantalla de inicio de Oscar y la contraseña `oscar` funciona.
- [ ] «Actualizar sistema» encuentra las actualizaciones de Raspberry Pi OS.
- [ ] Si algo falla, el registro de la construcción (paso «Construir la imagen») muestra el
      diagnóstico de la imagen base y el informe de `oscard.doctor`.
