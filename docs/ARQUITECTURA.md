# Arquitectura de Oscar OS 0.1

## Decisión de base

Oscar OS no escribe un núcleo ni un compositor: se apoya en Linux y en piezas estándar.

| Capa | Elección en 0.1 | Por qué |
|---|---|---|
| Sistema base | Cualquier distribución con Wayland (referencia: Debian 13 / Fedora 41+ / Arch) | Flatpak y PyGObject están empaquetados en todas |
| Compositor | `cage` (kiosco Wayland basado en wlroots) | Mínimo, estable, sin decoraciones propias: el shell ocupa toda la pantalla |
| Motor de interfaz | Chromium o Firefox en modo kiosco | `backdrop-filter`, animaciones con GPU y un entorno de desarrollo idéntico en cualquier SO |
| Shell | HTML + CSS + JS (Preact + htm vendorizados) | Sin compilación ni dependencias de red; se prueba en un navegador normal |
| Servicios | `oscard`, Python 3 solo con la biblioteca estándar | Sin `pip install` (PEP 668); PyGObject opcional para Flatpak y Gio |
| Apps | Flatpak + Flathub mediante libflatpak | API documentada, aislamiento, mismo backend que GNOME Software |

## Componentes

### oscard (`oscard/`)

| Módulo | Función |
|---|---|
| `server.py` | `ThreadingHTTPServer` en 127.0.0.1: estáticos del shell, API JSON, WebSocket; autenticación y CSP |
| `websocket.py` | RFC 6455 mínimo (máscaras, fragmentos, ping/pong, cierre) |
| `events.py` | Canal `/ws/events` para operaciones de la tienda y ajustes |
| `config.py` | Rutas XDG y ajustes validados por esquema (escritura atómica) |
| `routing.py`, `api/` | Registro de rutas y rutas por tema (archivos, escritorio, shell) |
| `files.py` | Archivos dentro de sus raíces (`$HOME` y unidades montadas, `drive:ID/…`), papelera freedesktop con restaurar (también `.Trash-UID` de cada unidad), vistas previas |
| `fileops.py` | Copiar y mover en segundo plano: progreso, cancelar, nombres sin sobrescribir, comprobación de cada copia |
| `drives.py` | Memorias USB y discos externos con UDisks2 (montar, expulsar, avisos al conectar) |
| `openwith.py` | «Abrir con…» y apps predeterminadas con Gio (`mimeapps.list`) |
| `screenshot.py` | Capturas con grim/slurp (geometría validada), copia con wl-copy |
| `displays.py`, `inputs.py`, `nightlight.py` | Pantallas por el IPC de Hyprland (con deshacer a los 15 s), teclado y panel táctil, luz nocturna con hyprsunset y horario |
| `media.py`, `clipboard.py`, `power.py` | Música (MPRIS) y teclas con indicador, historial del portapapeles (cliphist), batería (UPower) y modos de energía (power-profiles-daemon) |
| `sysupdates.py`, `keyring.py` | Actualizaciones del sistema con PackageKit; estado del llavero |
| `greetd.py` | Cliente del IPC de greetd y usuarios/sesiones para la pantalla de inicio (`greeter/`) |
| `terminal.py` | Un PTY (`os.forkpty`) por conexión `/ws/terminal`, con el `$SHELL` del usuario |
| `apps.py` | Entradas `.desktop` (Gio o lectura directa) y lanzamiento con Gio/`gtk-launch` |
| `system.py` | Información del sistema, controles rápidos (delegan en `devices/`), brillo, batería, energía |
| `devices/` | Wi‑Fi con `nmcli -t`, 802.1X por D-Bus de NetworkManager y VPN (`netextra.py`), sonido con `pactl -f json`, Bluetooth con BlueZ por D-Bus y su agente de emparejamiento (`bt_agent.py`); simulaciones para el modo desarrollo |
| `notifications.py` | Servidor `org.freedesktop.Notifications` 1.2 en el bus de sesión: texto sin marcas, iconos (tema, archivo o `image-data` → PNG), acciones y señales |
| `session_services.py` | Bloqueo (hyprlock) y reposo (hypridle) con configuraciones generadas desde Ajustes |
| `doctor.py` | Comprobación del sistema y listas de paquetes por distribución (las usa `scripts/instalar.sh`) |
| `net.py` | Cliente HTTPS con «Happy Eyeballs» (evita esperas si el IPv6 de la red falla) |
| `store/` | Catálogo de Flathub, catálogo demo, backend libflatpak, backend simulado y cola |

### Oscar Shell (`shell/`)

| Carpeta | Contenido |
|---|---|
| `js/core/` | Estado (almacenes con suscripción), cliente de API, ajustes, notificaciones, iconos, búsqueda difusa, calculadora, atajos |
| `js/wm/` | `layout.js` (distribuciones puras), `wm.js` (estado y acciones del gestor de ventanas), `Windows.js` (dibujo y arrastre) |
| `js/shell/` | Barra superior, dock, centro de control, barra de comandos, menú de Oscar, capas, Alt+Tab, portapapeles, calendario, música e indicador en pantalla, energía, emparejamiento Bluetooth |
| `js/apps/` | Archivos, Ajustes (páginas en `settings/`), Terminal (xterm.js), Tienda (`store/`), Bienvenida, Acerca de |
| `greeter/` | Pantalla de inicio de sesión (página sin módulos; el anfitrión GTK está en `/greeter`) |
| `css/` | `oscar.css` (identidad y shell), `apps.css`, `store.css` |
| `assets/` | Logotipo, iconos de apps, textura de ruido y recursos de la demo |

### Gestor de ventanas

- Cada espacio de trabajo tiene una lista ordenada de ventanas en mosaico, una
  distribución (`tile`, `columns`, `grid`, `monocle`) y una proporción principal.
- `computeTiles()` es una función pura (probada con `node --test`): sin solapes y dentro
  del área útil (pantalla menos barra superior y, si no se oculta, el dock).
- Todas las ventanas viven en una sola capa del DOM: cambiar de espacio solo las
  desplaza y oculta, así una terminal no pierde su sesión al moverla de espacio.
- Ventanas flotantes (arrastrar y redimensionar), maximizado sobre el mosaico,
  minimizado al dock, historial de foco para decidir qué ventana se enfoca al cerrar.

**Límite de la sesión `cage` (fase 1):** el mosaico gestiona las ventanas de las apps de
Oscar; las nativas (por ejemplo, las de Flatpak) se abren a pantalla completa sobre el shell.
La sesión **«Oscar OS (Hyprland)» (fase 2)** resuelve esto: el mosaico lo hace Hyprland
para todas las ventanas y el shell se reparte en superficies wlr-layer-shell. El mismo
código del shell funciona en los dos modos: con `?surface=…` o `?app=…` las órdenes del
gestor de ventanas van a oscard (`/api/wm/*`) en vez de al gestor JS. Ver
[FASE-2-HYPRLAND.md](FASE-2-HYPRLAND.md).

## Seguridad

- oscard solo escucha en `127.0.0.1`. Cada arranque genera un token aleatorio de 256 bits.
- La URL `/?token=…` lo cambia por una cookie `HttpOnly; SameSite=Strict` por puerto.
  La API acepta también `Authorization: Bearer` para herramientas locales.
- Se rechazan cabeceras `Host` ajenas (DNS rebinding) y `Origin` ajenos en peticiones que
  cambian estado y en todos los WebSocket (que no siguen CORS).
- CSP estricta en el shell: solo scripts propios; el HTML remoto (descripciones de
  Flathub) se convierte en bloques de texto en el servidor y nunca se inserta como HTML.
- Archivos: normalización + `realpath` + comprobación de prefijo; nombres validados.
- Tienda y sistema: nada se pasa a un intérprete de órdenes. libflatpak recibe refs
  construidas con identificadores validados (`^[A-Za-z_][\w-]*(\.[\w-]+){2,}$`); los
  controles usan listas de argumentos fijas con valores numéricos acotados.
- En la sesión, la URL con token no aparece en la línea de órdenes del navegador: se
  abre un lanzador HTML en `$XDG_RUNTIME_DIR/oscar-os` (0700).
- La Terminal ejecuta lo que escribe el usuario en su propio `$SHELL`: es su función.
  Por eso está detrás de la misma autenticación y comprobación de `Origin`.
- Wi‑Fi: la contraseña nunca va en la línea de órdenes (visible en `/proc`). Se escribe en
  un archivo 0600 de `$XDG_RUNTIME_DIR`, se pasa con `nmcli … passwd-file` y se borra al
  terminar. SSID y contraseña se validan (longitud y sin caracteres de control).
- Sonido y Bluetooth: solo se aceptan dispositivos que existen en la lista actual (nombres
  de `pactl`, direcciones `XX:XX:XX:XX:XX:XX` de BlueZ). Bluetooth usa la API D-Bus
  documentada de BlueZ, no `bluetoothctl`.
- Avisos de las apps: el texto se limpia de marcas en el servidor y los iconos se sirven
  por id de aviso (`/api/notifications/{id}/icon`, con `CSP: sandbox`), nunca por una ruta
  pedida desde el navegador.
- Bloqueo: la contraseña la comprueba hyprlock con PAM; oscard nunca la ve.
- Con `--url-file` (sesiones), el token solo se escribe en ese archivo 0600, no en la
  salida ni en el registro de la sesión (`~/.local/state/oscar-os/sesion.log`, también 0600).
- Instalador: paquetes de una lista fija validada, sin `eval`, opciones con valores
  conocidos y `sudo` solo para instalar paquetes y copiar archivos. `--pantalla-de-inicio`
  guarda copia «.antes-de-oscar» de `config.toml` de greetd y de su PAM, y se deshace.
- Archivos: las unidades montadas son raíces aparte (`drive:ID/…`, ID validado contra
  UDisks2); copiar y mover nunca sobrescriben, copian los enlaces como enlaces (no su
  destino) y borran el original solo tras comprobar la copia. Borrar para siempre solo se
  puede hacer desde la papelera.
- Capturas: argumentos fijos para grim/slurp; la geometría se valida con una expresión
  regular antes de pasarla a grim. Música: carátulas locales solo si sus primeros bytes son de
  una imagen (PNG, JPEG, WebP o GIF). Portapapeles: las líneas de cliphist van por la entrada
  estándar, nunca como argumentos.
- Pantallas y teclado: solo salidas que existen, modos de su lista y escalas fijas; valores
  de entrada validados por el esquema de ajustes. Cambios de pantalla con vuelta atrás.
- 802.1X: el perfil se crea con la API D-Bus de NetworkManager (la contraseña nunca va en la
  línea de órdenes) y valida el servidor con los certificados del sistema y el dominio.
  VPN: solo archivos de Descargas/Documentos que parecen una VPN, por `nmcli connection import`.
- Bluetooth: el agente responde a BlueZ solo con lo que la persona contesta; si nadie
  responde en 60 s, rechaza. PIN y claves validados (longitud y caracteres).
- Actualizaciones: PackageKit con `ONLY_TRUSTED` y `interactive=true` (polkit pide la
  contraseña); se mandan solo los identificadores que PackageKit devolvió.
- Pantalla de inicio: se ejecuta como el usuario sin privilegios de greetd; página local sin
  red, sin navegación fuera de ella y solo con usuarios y sesiones de sus propias listas. La
  contraseña va de la página a greetd (PAM) y no se guarda.

## Flujo de una instalación

```
Tienda ── POST /api/store/ops {action, app_id, source} ──► StoreService.submit (valida)
   ▲                                                         │
   │ store.op (rev creciente) por /ws/events                 ▼
   └──────────── OperationManager (un hilo por origen) ── FlatpakBackend.run
                       │                                    FlatpakTransaction:
                       │                                    ready · new-operation · changed
                       │                                    operation-error · run(cancellable)
                       ▼
                 backend.verify(op) ── consulta las refs instaladas
                       │
          «succeeded» solo si la verificación confirma el resultado
```
