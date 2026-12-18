# Oscar OS 0.1 «Alba»

Escritorio para Linux sencillo, fluido y translúcido: barra superior flotante, dock
centrado, centro de control, barra de comandos (`Super + Espacio`), ventanas en
mosaico con varios espacios de trabajo y una tienda de apps basada en Flatpak y Flathub.

Identidad visual: el logotipo de Oscar OS (`shell/assets/brand/`: el banner completo en
la pantalla de arranque y en «Acerca de», y una insignia circular con la cara en la
barra superior, el favicon y los iconos), el acento «Azul Oscar» `#2F8CFF` y el fondo
«Océano» tomados de sus azules, además de los fondos Aurora, Marea, Grafito y Duna,
iconos de trazo propios y animaciones cortas (200 ms) que respetan «reducir movimiento».

> Estado: prototipo funcional con dos sesiones. La **fase 1** («Oscar OS», con `cage`) gestiona
> sus propias ventanas. La **fase 2** («Oscar OS (Hyprland)», ver
> [docs/FASE-2-HYPRLAND.md](docs/FASE-2-HYPRLAND.md)) deja el mosaico a Hyprland para todas las
> apps, nativas incluidas. Para el uso diario hay Wi‑Fi (también eduroam), VPN, sonido y
> Bluetooth completos, avisos de las apps, bloqueo y suspensión, Archivos con memorias USB,
> Alt+Tab, capturas, pantallas y varios monitores, música, portapapeles, batería y modos de
> energía, actualizaciones del sistema, una pantalla de inicio propia, un asistente de bienvenida,
> un instalador (`scripts/instalar.sh`) y una imagen instalable preparada
> ([docs/IMAGEN-INSTALABLE.md](docs/IMAGEN-INSTALABLE.md)).
> Lee [Qué está verificado](#qué-está-verificado) antes de usarlo en un equipo real y sigue
> [docs/PRUEBA-EN-LINUX.md](docs/PRUEBA-EN-LINUX.md) para probarlo.

## Arquitectura en una imagen

```
Sesión Wayland «Oscar OS» (oscar-session)
 └─ cage (compositor kiosco) ── Chromium/Firefox en modo kiosco, o el quiosco WebKitGTK de Oscar
      └─ Oscar Shell  (shell/: HTML + CSS + JS con Preact/htm, sin compilación)
           barra superior · dock · centro de control · barra de comandos · avisos
           gestor de ventanas en mosaico + espacios de trabajo + atajos
           apps: Archivos · Ajustes · Terminal · Tienda · Acerca de
              │  HTTP + WebSocket en 127.0.0.1 (token → cookie HttpOnly, Host/Origin)
 └─ oscard  (oscard/: Python 3, solo biblioteca estándar)
      archivos ($HOME y memorias USB por UDisks2) · copiar/mover con progreso · «Abrir con» (Gio)
      ajustes (~/.config/oscar-os) · terminal (PTY real) · apps .desktop (Gio)
      Wi‑Fi (nmcli) · 802.1X (D-Bus de NetworkManager) · VPN (nmcli) · sonido (pactl/PipeWire)
      Bluetooth (BlueZ por D-Bus, con agente de emparejamiento) · música (MPRIS)
      pantallas y entrada (IPC de Hyprland) · luz nocturna (hyprsunset) · capturas (grim/slurp)
      portapapeles (cliphist) · batería y modos de energía (UPower, power-profiles-daemon)
      avisos de las apps (org.freedesktop.Notifications) · bloqueo y reposo (hyprlock, hypridle)
      actualizaciones del sistema (PackageKit) · tienda: API v2 de Flathub + libflatpak
Pantalla de inicio (greetd → cage → greeter/oscar_greeter.py con WebKitGTK)
```

Más detalle en [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md), la tienda en
[docs/TIENDA-FLATPAK.md](docs/TIENDA-FLATPAK.md) y el camino a una distribución en
[docs/HOJA-DE-RUTA.md](docs/HOJA-DE-RUTA.md).

## Requisitos e instalación

| Uso | Necesitas |
|---|---|
| Probar el escritorio (cualquier SO) | Python ≥ 3.10 y un navegador moderno (Chromium 105+, Firefox 110+) |
| Instalarlo en Linux | Debian/Ubuntu, Fedora o Arch (y derivadas): el instalador pone el resto |
| Pruebas de JavaScript | Node.js ≥ 20 |

En Linux, con tu usuario normal (pide la contraseña solo para instalar paquetes):

```bash
bash scripts/instalar.sh --solo-comprobar   # qué hay y qué falta, sin cambiar nada
bash scripts/instalar.sh                    # enseña el plan, pregunta e instala
python3 -m oscard.doctor                    # comprobar el sistema en cualquier momento
```

El instalador saca los paquetes de una lista fija del proyecto (`python3 -m oscard.doctor
--paquetes debian|fedora|arch`), instala solo los que existen en tus repositorios y avisa
de los que faltan, copia Oscar OS con `make install` y añade Flathub para tu usuario.
**Hyprland solo está en los repositorios oficiales de Arch y Ubuntu 26.04** (comprobado el
16-12-2026): en Debian 13, Ubuntu 24.04 y Fedora 44/45 se instala la sesión clásica con `cage`.
Detalles y lista de pruebas: [docs/PRUEBA-EN-LINUX.md](docs/PRUEBA-EN-LINUX.md).

Opcional: `bash scripts/instalar.sh --pantalla-de-inicio` cambia la pantalla de inicio de tu
distribución por la de Oscar (greetd), con el llavero desbloqueado al entrar. Guarda copia de lo
que cambia y se deshace con `--quitar-pantalla-de-inicio`.

**Instalar desde un USB:** la imagen basada en Arch (USB en vivo + instalador) se construye con
`bash iso/construir.sh` en un Arch, o en GitHub Actions. Ver [docs/IMAGEN-INSTALABLE.md](docs/IMAGEN-INSTALABLE.md).

**Raspberry Pi 5:** imagen para tarjeta SD sobre Raspberry Pi OS Lite de 64 bits, con la sesión
clásica (la gráfica del Pi 5 llega a OpenGL ES 3.1 y Hyprland pide 3.2). Se construye con
`sudo bash rpi/construir-rpi.sh` en un Linux arm64, o en GitHub Actions. Ver [docs/RASPBERRY-PI.md](docs/RASPBERRY-PI.md).

**Sin aceleración 3D** (una máquina virtual sin 3D, una tarjeta sin controlador): si Hyprland no
arranca, se abre la sesión clásica, y cage repite dibujando por software (`WLR_RENDERER=pixman`)
si no puede usar la tarjeta gráfica. Lo mismo hace la pantalla de inicio. Un aviso explica qué pasa.
En VirtualBox, activa la aceleración 3D para tener el escritorio completo.

## Compilar

No hay paso de compilación: el shell es estático y las bibliotecas JS están
vendorizadas en `shell/js/vendor/`. Para regenerar las ilustraciones de la demo:
`python3 tools/gen_demo_assets.py`.

## Ejecutar

**Modo desarrollo** (Linux, macOS o Windows; usa una carpeta personal de pruebas `.dev-home/`):

```bash
python3 -m oscard --dev --open      # en Windows: python -m oscard --dev --open
```

oscard imprime una URL `http://127.0.0.1:7171/?token=…`; ábrela en el navegador (con
`--open` se abre sola). Sin el token la API responde 401.

**Sobre tu carpeta personal real**: `python3 -m oscard --open`.

**Fase 2 sin Hyprland** (compositor simulado, para ver las superficies en un navegador):

```bash
python3 -m oscard --dev --compositor simulated --open   # abre también la URL «Superficies»
```

**Sesión completa de Linux**: `bash scripts/instalar.sh` (o, a mano y sin paquetes,
`sudo make install SESSIONDIR=/usr/share/wayland-sessions`).

Cierra sesión y elige en el gestor de sesiones (GDM, SDDM, greetd…) «Oscar OS» (fase 1,
`cage`) u «Oscar OS (Hyprland)» (fase 2; requisitos en
[docs/FASE-2-HYPRLAND.md](docs/FASE-2-HYPRLAND.md)). Desde una TTY: `oscar-session` u
`oscar-hyprland-session`; sin instalar, los mismos scripts en `session/`.

`oscarctl` controla el shell desde la terminal y los atajos: `oscarctl panel command`,
`oscarctl open store`, `oscarctl workspace 2`, `oscarctl layout next`, `oscarctl state`.

Opciones de `oscard`: `--port N` (0 = aleatorio), `--dev`, `--home RUTA`,
`--store auto|flatpak|browse|demo`, `--compositor auto|hyprland|simulated|none`,
`--notifications auto|on|off`, `--url-file RUTA`, `--open`, `--verbose`. Con `--url-file`
el token solo se escribe en ese archivo (0600), nunca en la salida ni en el registro.

## Atajos de teclado

La tecla Oscar es **Super** (en Ajustes → Teclado puedes cambiarla a **Ctrl+Alt**, útil
si el sistema anfitrión captura Super cuando pruebas en un navegador).

| Atajo | Acción | Atajo | Acción |
|---|---|---|---|
| Super+Espacio | Barra de comandos | Super+Q | Cerrar ventana |
| Super+A | Centro de control | Super+F | Maximizar / restaurar |
| Super+Intro | Nueva terminal | Super+T | Flotante / mosaico |
| Super+E / S / I | Archivos / Tienda / Ajustes | Super+M | Minimizar |
| Super+1…9 | Ir al espacio | Super+J/K, ←/→ | Enfocar siguiente/anterior |
| Super+Mayús+1…9 | Mover ventana al espacio | Super+Mayús+J/K | Mover en el mosaico |
| Super+Tab | Espacio siguiente | Super+Mayús+Intro | Hacer principal |
| Super+D | Distribución (mosaico, columnas, cuadrícula, monóculo) | Super+Mayús+H/L | Zona principal −/+ |
| Super+L | Bloquear la pantalla | Super+F1 | Chuleta de atajos |
| Alt+Tab | Cambiar de ventana (suelta Alt) | Super+V | Historial del portapapeles |
| Imprimir | Captura de toda la pantalla | Super+Mayús+S | Captura de una zona |
| Alt+Imprimir | Captura de la ventana activa | Alt+Mayús | Siguiente distribución de teclado (si hay varias) |
| Teclas de volumen, brillo y música | Con indicador en pantalla | Esc | Cerrar paneles |

También puedes arrastrar una ventana del mosaico sobre otra para intercambiarlas.

## Uso diario: red, sonido, Bluetooth, avisos y bloqueo

- **Wi‑Fi** (NetworkManager, con `nmcli` en modo para scripts): redes con su señal, conectar
  con contraseña, redes ocultas, desconectar y olvidar. La contraseña **nunca va en la línea
  de órdenes** (otros usuarios la verían en `/proc`): se pasa a `nmcli … passwd-file` en un
  archivo 0600 de `$XDG_RUNTIME_DIR` que se borra al momento. Si falla, se borra el perfil a medias.
- **Sonido** (PipeWire o PulseAudio, con `pactl -f json`): elegir la salida y el micrófono,
  volumen y silencio de cada uno y **volumen por aplicación**. Solo se aceptan dispositivos que existen.
- **Bluetooth** (BlueZ por D-Bus con Gio): encender, buscar (se detiene sola a los 30 s),
  emparejar, conectar, desconectar y olvidar, con la batería del dispositivo. Los dispositivos
  que piden un código aún no se pueden emparejar: se explica con un mensaje claro.
- **Avisos de las apps**: dentro de la sesión, oscard es el servidor
  `org.freedesktop.Notifications` (especificación 1.2). Los avisos llegan con su app, icono
  (del tema o `image-data`, convertido a PNG) y **botones de acción**, que vuelven a la app
  con `ActionInvoked`. «No molestar» deja pasar solo los críticos.
- **Bloqueo y reposo** (sesión Hyprland): `Super+L`, el candado del centro de control o el
  menú de Oscar lanzan **hyprlock** con la identidad de Oscar. La contraseña la comprueba el
  sistema (PAM), no oscard. **hypridle** atenúa, bloquea y suspende según Ajustes → Bloqueo y energía.
- **Integración de la sesión**: portales (`oscar-portals.conf`: Hyprland y, para elegir
  archivos, GTK), agente de polkit y `XDG_CURRENT_DESKTOP=Oscar:Hyprland`.

Todo está en el centro de control (las flechas abren cada lista) y en Ajustes. Si el equipo
no tiene el servicio, en modo desarrollo se usa una **simulación marcada como «Simulado»**;
fuera de él, la función aparece como no disponible.

## Uso diario (2): archivos, ventanas, pantallas y más

- **Archivos**: selección múltiple (Ctrl/Mayús), **copiar, cortar, pegar y arrastrar** con
  progreso y cancelar (el portapapeles de archivos se comparte entre ventanas). Nunca se
  sobrescribe: si el nombre existe, el nuevo es «x (2)». Cada archivo copiado se comprueba y,
  al mover a otra unidad, el original solo se borra tras comprobar la copia. **Papelera** con
  «Restaurar», «Eliminar definitivamente» y «Vaciar» (también las papeleras de las memorias USB).
  **Memorias USB y discos externos** (UDisks2): abrir y «Expulsar» con seguridad, con aviso al
  conectarlas. **«Abrir con…»** y Ajustes → Apps predeterminadas (estándar XDG `mimeapps.list`).
- **Alt+Tab**: ventanas por orden de uso, con la de su espacio de trabajo; en Hyprland el
  anfitrión GTK avisa cuando se suelta Alt, también si fue muy rápido.
- **Capturas** (grim y slurp): toda la pantalla, una zona o la ventana activa. Se guardan en
  Imágenes/Capturas de pantalla, se copian al portapapeles y salen en un aviso con miniatura.
- **Pantallas** (IPC de Hyprland): resolución, frecuencia, escala (solo las que encajan con la
  resolución), giro y colocación de varios monitores, con barra y dock en cada uno. Un cambio
  **se deshace solo a los 15 s** si no se confirma. **Luz nocturna** con horario (hyprsunset).
- **Teclado y ratón**: varias distribuciones (Alt+Mayús o el indicador de la barra), velocidad
  del puntero y panel táctil (tocar para hacer clic, desplazamiento natural, desactivar al escribir).
- **Volumen, brillo y micrófono** con indicador en pantalla; **música** (MPRIS) en el centro de
  control con carátula y controles; **historial del portapapeles** con Super+V (cliphist; se
  borra al desactivarlo).
- **Batería y energía**: tiempo restante (UPower), modos Ahorro/Equilibrado/Rendimiento
  (power-profiles-daemon o tuned-ppd) y aviso al 20 % y al 10 %. **Calendario** al pulsar la hora.

## Uso diario (3): redes, seguridad y sistema

- **Bluetooth con código**: agente `org.bluez.Agent1` propio; Oscar pregunta si el número
  coincide (móviles), muestra el que hay que teclear (teclados) o pide el PIN.
- **Wi‑Fi de empresa o universidad (eduroam)**: PEAP o TTLS con usuario, contraseña y dominio
  del certificado, por la API D-Bus de NetworkManager (la contraseña no pasa por la línea de
  órdenes). Solo se da por conectada si NetworkManager lo confirma.
- **VPN**: importar WireGuard (`.conf`) u OpenVPN (`.ovpn`) desde Descargas o Documentos y conectar.
- **Actualizaciones del sistema** (PackageKit) en Tienda → «Actualizar sistema», con progreso,
  cancelar y comprobación final; aviso automático (a diario o cada semana).
- **Pantalla de inicio de Oscar** (greetd) y **llavero** (gnome-keyring desbloqueado al entrar).
- **Asistente de bienvenida** en el primer inicio y Ajustes → **Privacidad**.

## La tienda

- **Modo `flatpak`** (Linux con libflatpak): catálogo de Flathub; instala, desinstala y
  actualiza con `FlatpakTransaction`, con progreso por operación, errores legibles,
  cancelación con `GCancellable` y verificación posterior de las refs instaladas.
  Por defecto instala para tu usuario (sin contraseña de administrador).
- **Modo `browse`** (sin Flatpak, con red): catálogo real de Flathub solo para explorar;
  el botón «Instalar» está desactivado y se explica por qué.
- **Catálogo de demostración**: 14 apps ficticias (`org.oscaros.Demo.*`) con
  operaciones simuladas, marcadas como «DEMO» / «simulación» en todas partes. Incluye una
  app que siempre falla y otra lenta para probar errores y cancelación.

Nunca se marca una app como instalada hasta que el backend lo comprueba.

## Pruebas

```bash
make test           # o:
python3 -m unittest discover -s tests -t .
node --test "tests/js/*.test.mjs"
```

## Qué está verificado

Verificado en Windows 11 (Python 3.11, navegador Chromium del entorno de desarrollo):

- El escritorio arranca y se ve: barra superior, dock, fondos, temas claro/oscuro,
  colores de acento, transparencia y desenfoque ajustables, avisos, luz nocturna.
- Barra de comandos con `Super+Espacio`: apps, ventanas, acciones, calculadora y
  búsqueda en la tienda.
- Mosaico (4 distribuciones), ventanas flotantes, maximizar, minimizar, mover ventanas
  entre espacios, indicadores de espacios y atajos (eventos de teclado sintéticos).
- Archivos: navegar, vista previa de texto/imagen, crear carpeta, renombrar, papelera
  freedesktop; las rutas no salen de la carpeta raíz.
- Ajustes persistentes en el demonio.
- Tienda: catálogo real de Flathub (portada, categorías, búsqueda, fichas con capturas,
  permisos y tamaños); en la demo, instalar, fallar, cancelar, actualizar y desinstalar
  con progreso y estado «Actividad».
- Fase 2 con el compositor simulado: abrir apps a través del compositor, mosaico y
  columnas, mover, minimizar y restaurar, cada superficie por separado (barra, dock,
  superposición, ventana de app) con paneles compartidos, y `oscarctl`.
- Uso diario, con servicios simulados: listas de Wi‑Fi, contraseña incorrecta y correcta,
  cambio de salida de sonido, silencio y volumen por app, búsqueda y emparejamiento
  Bluetooth, avisos de apps con foto, botones de acción, «No molestar» con avisos críticos,
  y el bloqueo, que fuera de Hyprland avisa en vez de fingir.
- Bloques 2 y 3, con servicios simulados: copiar a una memoria USB con progreso y aviso,
  tirar a la papelera de la memoria y restaurar, «Abrir con…», Alt+Tab (eventos sintéticos),
  capturas con miniatura y «Ver en la carpeta», cambio de resolución que se deshace solo a los
  15 s, distribución de teclado en la barra, indicador de volumen y brillo, tarjeta de música,
  portapapeles, calendario, batería con aviso al 18 %, emparejar un móvil confirmando el número,
  eduroam con contraseña mala y buena, importar y conectar una VPN, actualizar el sistema,
  asistente de bienvenida y pantalla de inicio (modo simulación, sin greetd).
- Los nombres de todos los paquetes del instalador, contra los repositorios oficiales de
  Debian 13, Ubuntu 24.04 y 26.04, Fedora 44, 45 y rawhide y Arch (`tools/comprobar_paquetes.py`,
  16 y 17-12-2026). Todos existen salvo hyprsunset fuera de Arch (Oscar usa entonces su filtro).
- 209 pruebas de Python y 15 de JavaScript. Se omiten 3 en Windows: la terminal PTY, las
  rutas de iconos POSIX y la del instalador ejecutado como root. GitHub las ejecuta en Linux
  en cada envío (`.github/workflows/pruebas.yml`): `make check` con un usuario normal y, como
  root, la negativa del instalador a seguir. Los servicios nuevos (UDisks2, MPRIS, PackageKit, NetworkManager 802.1X,
  el agente de BlueZ, greetd, cliphist, grim…) se prueban con buses D-Bus, sockets u órdenes falsos. Las órdenes exactas de `nmcli`/`pactl` y las llamadas D-Bus a BlueZ
  se prueban con dobles. Las del servidor de avisos, con un bus falso. El instalador, contra
  `apt`/`dnf`/`pacman`, `sudo`, `make` y `flatpak` falsos que solo anotan lo que se les pide.
  Los lanzadores de sesión (paso a la sesión clásica y dibujo por software), con `cage` y
  Hyprland falsos.

**No verificado** (falta un Linux): el backend libflatpak contra Flatpak real (solo contra
un doble de su API), la terminal PTY, el lanzamiento de apps `.desktop`, las acciones de
energía, la sesión `cage` (también su modo sin aceleración 3D y el quiosco WebKitGTK), toda la fase 2 sobre Hyprland real (configuración generada, IPC
real y anfitrión GTK/WebKitGTK) y todo lo de uso diario contra servicios reales:
NetworkManager (también 802.1X y VPN), PipeWire, BlueZ y su agente, el servidor de avisos con
apps de verdad, hyprlock, hypridle, hyprsunset, grim/slurp, cliphist, UDisks2, UPower,
power-profiles-daemon, PackageKit, MPRIS, greetd y la pantalla de inicio, gnome-keyring,
portales, polkit, varios monitores, el instalador en una distribución real y la imagen
instalable (se construye en GitHub; en VirtualBox sin aceleración 3D se quedaba en una pantalla
de errores, y el modo sin aceleración que lo corrige aún no se ha probado).
[docs/PRUEBA-EN-LINUX.md](docs/PRUEBA-EN-LINUX.md) tiene la lista para comprobarlo.

## Estructura

```
oscard/            demonio (servidor, WebSocket, archivos y operaciones, unidades, «abrir con», terminal,
                   apps, sistema, avisos, bloqueo, pantallas, luz nocturna, capturas, música, portapapeles,
                   energía, actualizaciones, llavero, greetd, tienda, oscarctl, doctor)
oscard/api/        rutas de la API por tema (archivos, escritorio, shell)
oscard/devices/    Wi‑Fi (nmcli), sonido (pactl), Bluetooth (BlueZ) y sus simulaciones
oscard/store/      catálogo Flathub, demo, backend libflatpak, cola de operaciones
oscard/compositor/ fase 2: IPC de Hyprland (dos dialectos), compositor simulado, configuración
shellhost/         fase 2: anfitrión GTK de las superficies wlr-layer-shell y ventanas de app
oscard/data/       catálogo de demostración
shell/             interfaz: index.html, css/, js/ (core, wm, shell, apps), assets/
session/           sesiones cage (fase 1) y Hyprland (fase 2), pantalla de inicio, oscarctl, .desktop, portales
greeter/           pantalla de inicio de sesión para greetd (la página está en shell/greeter/)
scripts/           instalar.sh (Debian/Ubuntu, Fedora, Arch)
packaging/arch/    PKGBUILD del paquete oscar-os
iso/               imagen en vivo + instalador (archiso): construir.sh, paquetes y archivos del sistema en vivo
rpi/               imagen para tarjeta SD del Raspberry Pi 5 (Raspberry Pi OS Lite + Oscar OS)
tests/             pruebas de Python y JavaScript
tools/             generador de iconos de la demo y comprobación de nombres de paquete
docs/              arquitectura, tienda, fase 2, prueba en Linux, imagen instalable, Raspberry Pi y hoja de ruta
.github/workflows/ en GitHub: pruebas en cada envío (pruebas.yml) e imágenes para PC (imagen.yml) y Raspberry Pi 5 (imagen-rpi.yml)
```

## Licencias de terceros

Preact (MIT), htm (Apache-2.0) y xterm.js (MIT): ver `shell/js/vendor/`. El logotipo de
Oscar OS lo aportó el propietario del proyecto; iconos y fondos son originales del proyecto.
