# Fase 2: mosaico nativo con Hyprland

En la fase 1 (sesión «Oscar OS», con `cage`) el shell es una sola página que coloca en
mosaico solo las apps de Oscar; las apps nativas se abren a pantalla completa encima.
En la fase 2 (sesión «Oscar OS (Hyprland)») el mosaico lo hace **Hyprland** para todas
las ventanas, y la interfaz de Oscar se reparte en superficies `wlr-layer-shell`.

## Arquitectura

```
Hyprland  (configuración generada por oscard: Lua en ≥ 0.56, hyprlang en versiones anteriores)
 ├─ mosaico, espacios, foco, bordes redondeados, desenfoque, animaciones y atajos Super+…
 ├─ apps nativas (Flatpak, .desktop) y apps de Oscar (app_id org.oscaros.Files, …) en el mismo mosaico
 └─ oscar-hyprland-start (exec-once / hyprland.start)
      ├─ oscard --compositor hyprland      IPC: .socket.sock (órdenes) + .socket2.sock (eventos)
      └─ oscar_shell_host.py --surfaces    GTK 3 + gtk-layer-shell + WebKitGTK
           ├─ oscar-wallpaper  (capa BACKGROUND)  /?surface=wallpaper   fondo + pista de espacio vacío
           ├─ oscar-topbar     (capa TOP, zona 46 px) /?surface=topbar  logo, espacios, reloj, estado
           ├─ oscar-dock       (capa TOP, zona = dock) /?surface=dock    dock + menú contextual
           └─ oscar-overlay    (capa OVERLAY)       /?surface=overlay   barra de comandos, centro de control, avisos
      Apps de Oscar: oscar_shell_host.py --app files  →  /?app=files  (ventana normal del compositor)
```

- **Estado**: oscard lee `j/clients`, `j/activeworkspace`, `j/activewindow` y la opción
  `general:layout`, lo normaliza (`oscard/compositor/state.py`) y lo emite como evento
  `wm.state` a todas las superficies. Ante cada evento del socket de eventos vuelve a leer
  el estado completo (con 60 ms de margen), en lugar de seguir cada cambio.
- **Órdenes**: el shell envía `POST /api/wm/action` (`workspace`, `move`, `focus`, `close`,
  `float`, `maximize`, `minimize`, `restore`, `cycle`, `swap`, `promote`, `layout`, `ratio`).
  oscard valida cada valor (espacio 1–9, dirección hexadecimal, nombres fijos) y lo traduce
  al dialecto de Hyprland. Ningún texto del usuario llega al compositor.
- **Dialectos**: Hyprland ≥ 0.55 despacha expresiones Lua
  (`dispatch hl.dsp.focus({ workspace = "2" })`); las versiones anteriores usan
  `dispatch workspace 2`. Se elige por `j/version` y, si Hyprland no acepta una orden,
  se prueba el otro dialecto y se recuerda.
- **Paneles compartidos**: la barra, el dock y la superposición son páginas distintas. El
  panel abierto vive en oscard (`POST /api/shell/panel`, evento `shell.panel`): el botón de
  la barra abre el centro de control, que se dibuja en la superposición.
- **Atajos**: los captura Hyprland. Los del gestor de ventanas usan sus propios
  despachadores; los de Oscar llaman a `oscarctl` (por ejemplo `Super+Espacio` →
  `oscarctl panel command`). Minimizar lleva la ventana al espacio especial
  `special:oscar-minimizadas`; oscard recuerda su espacio para restaurarla.
- **Distribuciones**: Mosaico → `master`, Columnas → `scrolling`, Cuadrícula → `dwindle`,
  Monóculo → `monocle` (Hyprland 0.5x las trae todas; en versiones antiguas solo
  `master` y `dwindle`). `Super+D` las recorre.
- **Zonas de clic**: cada página informa al anfitrión de qué rectángulos reciben el
  puntero (`{"type": "input", "rects": …}`); el resto de la superficie deja pasar los clics
  a las ventanas. La superposición solo toma el teclado (modo `exclusive`) mientras hay un
  panel abierto.
- **Desenfoque**: lo hace Hyprland (`layerrule` blur + ignorar píxeles transparentes en
  `oscar-topbar`, `oscar-dock` y `oscar-overlay`); dentro de esas páginas se desactiva el
  `backdrop-filter`.

## Instalación y arranque (Linux)

```bash
bash scripts/instalar.sh --sesion hyprland
```

El instalador pone Hyprland, hyprlock, hypridle, gtk-layer-shell, WebKitGTK, los portales y
un agente de polkit. Comprobado el 16-12-2026: Hyprland y sus piezas solo están en los
repositorios oficiales de **Arch** y **Ubuntu 26.04**. En Debian 13, Ubuntu 24.04 y Fedora 44/45
no están, así que allí hay que instalar Hyprland por otra vía antes. Guía completa y lista de
pruebas: [PRUEBA-EN-LINUX.md](PRUEBA-EN-LINUX.md).

Elige «Oscar OS (Hyprland)» en el gestor de sesiones, o desde una TTY:
`./session/oscar-hyprland-session` (sin instalar) / `oscar-hyprland-session` (instalado).

Para ver la configuración que se generará: `python3 -m oscard.compositor.hyprconf --out /tmp/oscar --format auto`.

### Probar sin Hyprland (cualquier sistema)

```bash
python3 -m oscard --dev --compositor simulated --open
```

oscard imprime una segunda URL («Superficies») que abre `/?surface=preview`: todas las
superficies en una página, con un compositor simulado en memoria. Las apps de Oscar se
ven dentro de sus mosaicos; las nativas, como marcadores. Cada superficie suelta también
se puede abrir: `/?surface=topbar`, `/?surface=dock`, `/?surface=overlay`,
`/?surface=wallpaper` y `/?app=files`.

## Qué está verificado

En Windows, con el compositor simulado y el navegador integrado:

- Abrir apps desde atajos, dock y barra de comandos a través de `/api/wm/open`; mosaico
  `master` y columnas (`scrolling`), mover ventanas entre espacios, minimizar y restaurar.
- Las superficies sueltas: barra (cambia de espacio y abre el centro de control en la
  superposición), dock (menú contextual propio, «Nueva ventana»), superposición (barra de
  comandos compartida) y ventana de app (`/?app=settings`).
- `oscarctl` contra oscard (paneles, abrir apps, espacio, distribución, minimizar,
  restaurar) y rechazo de órdenes no válidas.
- 15 pruebas automáticas nuevas (`tests/test_compositor.py`): IPC de Hyprland simulado
  en los dos dialectos (órdenes exactas, cambio de dialecto, entradas no válidas),
  compositor simulado, configuración generada en los dos formatos, `oscarctl`, rutas del
  servidor, redirección segura tras iniciar sesión y validación de mensajes del anfitrión.

## Qué falta por verificar (necesita Linux con Hyprland)

- **Hyprland real**: que acepte la configuración generada (sobre todo la Lua, escrita a
  partir de la documentación de la 0.57), los atajos, las reglas de capas y el IPC.
  En Lua faltan los atajos de ratón para mover y redimensionar ventanas: no encontré su
  sintaxis documentada.
- **Anfitrión GTK** (`shellhost/oscar_shell_host.py`): no se ha ejecutado nunca. Puntos a
  comprobar: transparencia de WebKitGTK sobre las capas, regiones de entrada con pycairo,
  modo de teclado de gtk-layer-shell y el `app_id` de las ventanas de app.
- Varios monitores (hoy las superficies se crean en el monitor principal), luz nocturna
  (en la superposición; mejor con `hyprsunset`) y rendimiento de cuatro vistas WebKit.
- Bloqueo y reposo: que hyprlock acepte la configuración generada (logo, campo de contraseña)
  y que hypridle atenúe, bloquee y suspenda con los tiempos de Ajustes.
- Avisos: que oscard obtenga `org.freedesktop.Notifications` antes que cualquier otro servicio
  y que las acciones lleguen a apps reales (`notify-send -A`).

## Cómo seguir

1. Instalar en una máquina virtual con Hyprland 0.57 y arrancar «Oscar OS (Hyprland)».
2. Revisar `hyprctl configerrors` y el registro de la sesión (`~/.local/state/oscar-os/sesion.log`).
3. Ajustar la configuración Lua si algo no encaja y añadir los atajos de ratón.
4. Añadir una prueba de integración que arranque Hyprland sin pantalla (backend
   headless) y ejecute `oscarctl` contra él.
