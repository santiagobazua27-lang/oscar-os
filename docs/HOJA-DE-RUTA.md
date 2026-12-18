# Hoja de ruta: de prototipo a distribución instalable

## Fase 1 — validar en Linux (siguiente paso; guía en [PRUEBA-EN-LINUX.md](PRUEBA-EN-LINUX.md))

- Ejecutar Oscar OS en un Linux real (máquina virtual con Debian 13 o Fedora) y comprobar:
  libflatpak (instalar, actualizar, desinstalar, cancelar, errores de red, polkit en
  «Todo el sistema»), terminal PTY, lanzamiento de `.desktop`, controles del sistema,
  acciones de energía y la sesión `cage`.
- CI en Linux: hecho para `make check`, que GitHub ejecuta en cada envío
  (`.github/workflows/pruebas.yml`). Falta una prueba de integración con un repositorio
  Flatpak local de prueba (sin depender de Flathub).

## Fase 2 — compositor para el mosaico nativo (en marcha)

**Hecho** (detalles en [FASE-2-HYPRLAND.md](FASE-2-HYPRLAND.md)): sesión «Oscar OS (Hyprland)»,
configuración generada para la versión instalada (Lua o hyprlang), oscard conectado al IPC de
Hyprland en sus dos dialectos, superficies wlr-layer-shell (fondo, barra, dock, superposición)
con un anfitrión GTK 3 + WebKitGTK, apps de Oscar como ventanas propias, `oscarctl` para los
atajos y un compositor simulado para probarlo todo en un navegador.
**Pendiente**: probarlo en un Hyprland real, atajos de ratón en la configuración Lua, varios
monitores y una prueba de integración con Hyprland sin pantalla.

Plan original de la fase, para referencia:

- Migrar la sesión a un compositor en mosaico con IPC (Hyprland, Sway/SwayFX o niri) o a
  uno propio sobre wlroots/Smithay.
- Convertir la barra superior, el dock, la barra de comandos y el centro de control en
  superficies `wlr-layer-shell` (por ejemplo, GTK 4 + gtk4-layer-shell + WebKitGTK
  cargando las mismas vistas del shell), con desenfoque del compositor.
- Sustituir el gestor de ventanas en JS por el del compositor: los espacios de trabajo,
  el foco y los atajos (`Super+…`) se configuran en el compositor y el shell solo los
  refleja por IPC. `layout.js` sirve de especificación del comportamiento.
- Cada app de Oscar pasa a ser una ventana propia (o una app GTK nativa).

## Fase 3 — sistema base y servicios (en marcha)

**Hecho** (pendiente de probar en Linux real, ver [PRUEBA-EN-LINUX.md](PRUEBA-EN-LINUX.md)):
Wi‑Fi, sonido y Bluetooth completos (con agente de emparejamiento), 802.1X por la API D-Bus de
NetworkManager y VPN WireGuard/OpenVPN; avisos `org.freedesktop.Notifications`; bloqueo con
hyprlock y reposo con hypridle; portales y polkit; Archivos con copiar/mover, papelera con
restaurar, memorias USB (UDisks2) y «Abrir con»; Alt+Tab; capturas (grim/slurp); pantallas y
varios monitores por el IPC de Hyprland, con deshacer a los 15 s; luz nocturna (hyprsunset);
teclado y panel táctil; indicador en pantalla y música (MPRIS); portapapeles (cliphist); batería,
modos de energía y avisos; calendario; actualizaciones del sistema con PackageKit; pantalla de
inicio propia para greetd y llavero desbloqueado con PAM; asistente de bienvenida; instalador y
`python3 -m oscard.doctor`.

**Pendiente**:

- Redes Wi‑Fi 802.1X con certificado propio (CA privada) y el resto de la red por D-Bus en lugar de `nmcli`.
- Unidades cifradas (LUKS) en Archivos y grabación de pantalla.
- Accesibilidad: lector de pantalla (Orca), alto contraste, escalado de texto.
- Idioma del sistema (localed) en el asistente de bienvenida.

## Fase 4 — imagen instalable (preparada: [IMAGEN-INSTALABLE.md](IMAGEN-INSTALABLE.md))

**Hecho, sin construir ni probar**: paquete de Arch (`packaging/arch/PKGBUILD`) y perfil de archiso
(`iso/construir.sh`): USB en vivo que entra en Oscar OS y «Instalar Oscar OS» con archinstall
(paquetes y servicios ya elegidos), logo en el menú de arranque, construcción en GitHub Actions.
**Pendiente**: construirla y probarla, repositorio propio firmado, Calamares, Plymouth y Secure Boot.

Opciones que se valoraron:

1. **Imagen atómica** (preferida para un sistema «Flatpak primero»): Fedora Atomic con
   `bootc`/rpm-ostree o la plantilla de Universal Blue. El sistema base es inmutable, las
   apps llegan por Flatpak y las actualizaciones son transaccionales con vuelta atrás.
2. **Distribución clásica**: Debian con `live-build` (ISO en vivo + instalador Calamares)
   o Arch con `archiso`.

Tareas comunes:

- Empaquetar oscard y el shell (`.deb`/`.rpm` o capa de la imagen), con un servicio de
  usuario de systemd en lugar del arranque desde el script de sesión.
- Configurar Flathub por defecto, la sesión «Oscar OS» como predeterminada y el tema de
  arranque (Plymouth) y del cargador con el logotipo.
- Instalador gráfico (Calamares) con la identidad de Oscar; asistente de primer inicio
  (idioma, red, cuenta, privacidad, Flathub).
- Firma de paquetes/imágenes, canal de actualizaciones, política de seguridad y pruebas
  en hardware real (GPU Intel/AMD/NVIDIA, portátiles con batería y brillo).
- Documentación de usuario, licencias y créditos de los componentes incluidos.
