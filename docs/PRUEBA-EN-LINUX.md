# Instalar y probar Oscar OS en Linux

Oscar OS se ha desarrollado y probado en Windows con servicios **simulados** (red, sonido,
Bluetooth, compositor). Esta guía sirve para instalarlo en un Linux de verdad y comprobar,
punto por punto, lo que todavía no se ha podido probar con hardware real.

> Consejo: pruébalo primero en un equipo de repuesto o en una máquina virtual con aceleración
> 3D (QEMU/virt-manager con `virtio-gpu` y OpenGL, o VirtualBox con VMSVGA y «Habilitar
> aceleración 3D», donde puede ir peor). Hyprland necesita una GPU que funcione con Wayland.
> Sin 3D, Oscar OS abre la sesión clásica dibujada por software, más lenta, y lo avisa.

## 1. Qué distribución elegir

Comprobado el 16 de diciembre de 2026 contra los repositorios oficiales
(`tools/comprobar_paquetes.py`):

| Distribución | Sesión «Oscar OS (Hyprland)» | Sesión clásica «Oscar OS» (cage) |
|---|---|---|
| Arch Linux y derivadas (EndeavourOS, CachyOS…) | Sí: todo está en los repositorios | Sí |
| Ubuntu 26.04 | Sí: hyprland, hyprlock, hypridle, portal y hyprpolkitagent | Sí |
| Debian 13, Ubuntu 24.04 | No: Hyprland no está en sus repositorios | Sí |
| Fedora 44 y 45 | No: Hyprland ya no está en los repositorios oficiales | Sí |

En las distribuciones sin Hyprland, el instalador elige solo la sesión clásica. Si instalas
Hyprland por otra vía (por ejemplo, un repositorio de la comunidad), vuelve a ejecutar el
instalador con `--sesion hyprland`. El instalador no añade repositorios de terceros por su cuenta.

Para usarlo a diario, lo más completo es **Arch** o **Ubuntu 26.04**: el bloqueo de pantalla
(hyprlock), la suspensión por inactividad (hypridle) y el mosaico nativo solo existen en la
sesión Hyprland. El resto de piezas nuevas (grim, slurp, wl-clipboard, cliphist, playerctl,
udisks2, power-profiles-daemon o tuned-ppd, PackageKit, gnome-keyring, greetd y el complemento
OpenVPN) está en todas (comprobado el 17-12-2026), salvo **hyprsunset, que solo está en Arch**: en
las demás la luz nocturna la pone Oscar con un filtro propio.

## 2. Instalar

Copia la carpeta del proyecto al equipo y, **con tu usuario normal** (sin `sudo`):

```bash
cd oscar-os
bash scripts/instalar.sh --solo-comprobar   # qué hay y qué falta; no cambia nada
bash scripts/instalar.sh                    # enseña el plan, pregunta y después instala
```

El instalador:

1. Detecta la familia de la distribución (Debian/Ubuntu, Fedora o Arch).
2. Saca la lista de paquetes de `python3 -m oscard.doctor --paquetes …`. Es una lista fija del
   proyecto: valida cada nombre y, si hay alternativas, elige la primera que exista en tus
   repositorios. Lo que no está se lista como «No están en tus repositorios».
3. Instala los paquetes con `apt-get`, `dnf` o `pacman`. Es el único momento en que pide la contraseña.
4. Copia Oscar OS con `make install` (por defecto en `/usr/local`; las sesiones van a
   `/usr/share/wayland-sessions`, que es la carpeta que leen GDM, SDDM y compañía).
5. Añade Flathub **para tu usuario** con el método documentado
   (`flatpak remote-add --user --if-not-exists flathub …`).
6. Comprueba el resultado con `python3 -m oscard.doctor`.

Opciones: `--sesion hyprland|cage|ambas|auto`, `--prefijo DIR`, `--sin-paquetes`,
`--sin-flathub`, `-s/--si` (no pregunta), `--desinstalar` (quita Oscar OS, pero no los
paquetes ni tus ajustes).

Después cierra la sesión y elige **«Oscar OS (Hyprland)»** (o «Oscar OS») en el menú de
sesiones de la pantalla de inicio de sesión.

## 3. Comprobar el sistema

```bash
python3 -m oscard.doctor          # informe legible
python3 -m oscard.doctor --json   # lo mismo, para otros programas
```

- ✔: listo.
- `!`: aviso. La sesión arranca, pero falta una función (bloqueo, Bluetooth…). Debajo dice cómo arreglarlo.
- ✖: imprescindible. La sesión indicada no puede arrancar.

## 4. Lista de pruebas

Marca cada punto. Si algo falla, mira el apartado 5.

### Sesión
- [ ] En la pantalla de inicio aparecen «Oscar OS (Hyprland)» y «Oscar OS».
- [ ] Al entrar se ven el fondo, la barra superior y el dock, y `Super+Espacio` abre la barra de órdenes.
- [ ] `oscarctl state` muestra los espacios y las ventanas abiertas.
- [ ] Una app nativa (por ejemplo, Firefox) entra en el mosaico junto a las de Oscar.
- [ ] Sin aceleración 3D (máquina virtual sin 3D): al entrar en «Oscar OS (Hyprland)» se abre la
      sesión clásica con el aviso «Oscar OS va sin aceleración 3D», y la pantalla de inicio se ve.
      Sin Chromium ni Firefox, la sesión clásica usa el quiosco WebKitGTK de Oscar.

### Wi‑Fi (NetworkManager)
- [ ] Centro de control → flecha de Wi‑Fi: la lista coincide con `nmcli device wifi list`.
- [ ] Red protegida con una contraseña **incorrecta**: aparece «Contraseña incorrecta o la red no respondió.» y
      `nmcli connection show` no deja un perfil a medias.
- [ ] Con la contraseña correcta se conecta. Mientras conecta, `ps -ef | grep nmcli` **no** muestra la
      contraseña, y al acabar no queda ningún `$XDG_RUNTIME_DIR/.oscar-wifi-*`.
- [ ] Red oculta («Red oculta…»), Desconectar, Olvidar (en Ajustes → Wi‑Fi) y apagar y encender el Wi‑Fi.

### Sonido (PipeWire + pactl)
- [ ] Ajustes → Sonido: al cambiar la salida, `pactl get-default-sink` cambia también.
- [ ] Con algo sonando en Firefox aparece «Volumen por aplicación», y el deslizador cambia solo esa app.
- [ ] Silenciar el micrófono: `pactl get-source-mute @DEFAULT_SOURCE@` dice `yes`.
- [ ] El deslizador de volumen del centro de control sigue a la salida elegida.

### Bluetooth (BlueZ)
- [ ] Encender y apagar. «Buscar» encuentra los dispositivos cercanos y se detiene solo a los 30 s.
- [ ] Emparejar unos auriculares o un altavoz: quedan emparejados, de confianza y conectados (`bluetoothctl devices Paired`).
- [ ] Desconectar, conectar y Olvidar.
- [ ] Un móvil: Oscar pregunta si el número coincide con el del móvil; «Coincide» empareja y «No coincide» cancela.
- [ ] Un teclado que pide código: Oscar muestra el número que hay que teclear en él (y pulsar Intro).
- [ ] `busctl call org.bluez /org/bluez org.bluez.AgentManager1 RequestDefaultAgent o /org/oscaros/BluetoothAgent`
      no debería hacer falta: el agente de Oscar ya es el predeterminado (si no, mira el registro de la sesión).

### Avisos de las apps (org.freedesktop.Notifications)
- [ ] `notify-send "Hola" "Prueba"`: aparece un aviso emergente y queda en el centro de control.
- [ ] `notify-send -A ok=Aceptar -A no=Cancelar "¿Seguro?" "Elige una opción"`: salen dos botones y,
      al pulsar uno, `notify-send` imprime su clave (`ok` o `no`).
- [ ] Con «No molestar» activado, `notify-send "x"` no aparece, pero `notify-send -u critical "Batería" "10 %"` sí.
- [ ] `notify-send -i firefox "Con icono" "Texto"` muestra el icono del tema.
- [ ] Un aviso con `<b>negrita</b>` o enlaces se ve como texto limpio.
- [ ] `gdbus call --session --dest org.freedesktop.Notifications --object-path /org/freedesktop/Notifications
      --method org.freedesktop.Notifications.GetServerInformation` responde `('Oscar OS', 'Oscar OS', …)`.
- [ ] Si mako, dunst o swaync estaban en marcha, Ajustes → Notificaciones dice «En conflicto».

### Wi‑Fi de empresa o universidad y VPN
- [ ] eduroam (u otra red 802.1X): usuario, contraseña y dominio del certificado → conecta y queda guardada
      (`nmcli -f NAME,TYPE connection show`); con la contraseña mala, el formulario lo dice y no queda perfil a medias.
- [ ] Ajustes → VPN → «Añadir desde un archivo…» con un `.conf` de WireGuard en Descargas → aparece y conecta.
- [ ] Un `.ovpn`: si falta `network-manager-openvpn`/`NetworkManager-openvpn`, el error lo dice.

### Archivos y memorias USB (UDisks2)
- [ ] Al enchufar una memoria USB sale el aviso «Unidad conectada» y «Abrir» la monta y la muestra.
- [ ] Copiar una carpeta grande a la memoria: barra de progreso, se puede cancelar (no queda el archivo a medias).
- [ ] Mover de la carpeta personal a la memoria: el original solo desaparece al terminar.
- [ ] «Expulsar» la memoria: aviso «Ya puedes retirarla» (y la luz de la memoria se apaga).
- [ ] Tirar algo a la papelera desde la memoria y restaurarlo desde Papelera → «La papelera de … tiene …».
- [ ] «Abrir con…» lista las apps instaladas para ese tipo; «Usar siempre» lo recuerda (`xdg-mime query default text/plain`).

### Escritorio: Alt+Tab, capturas, pantallas, música, portapapeles
- [ ] Alt+Tab con 3 ventanas: aparece el selector; al soltar Alt se cambia a la elegida (también con Alt+Tab muy rápido).
- [ ] `Imprimir`, `Super+Mayús+S` (elige una zona con el ratón) y `Alt+Imprimir`: la captura se guarda en
      Imágenes/Capturas de pantalla, se puede pegar (Ctrl+V) y el aviso muestra la miniatura.
- [ ] Ajustes → Pantallas: cambiar la resolución; sin pulsar «Mantener», a los 15 s vuelve la anterior.
      Con un monitor externo: barra y dock en los dos y «A la izquierda/derecha» funciona.
- [ ] Luz nocturna (con hyprsunset instalado): toda la pantalla se vuelve cálida; el horario la enciende y apaga.
- [ ] Teclas de volumen, brillo y silencio del micrófono: indicador en pantalla. Con Spotify o un vídeo en el
      navegador: la música sale en el centro de control y las teclas de música funcionan.
- [ ] `Super+V`: lo copiado antes aparece (texto e imágenes); desactivar el historial lo borra (`cliphist list` vacío).
- [ ] Ajustes → Teclado y ratón: añadir «Inglés (EE. UU.)» y cambiar con Alt+Mayús o el indicador de la barra;
      tocar para hacer clic y desplazamiento natural en el panel táctil.

### Batería, energía y actualizaciones
- [ ] En un portátil: el centro de control muestra el porcentaje y el tiempo restante (UPower) y los modos
      Ahorro/Equilibrado/Rendimiento cambian `powerprofilesctl get`.
- [ ] Tienda → «Actualizar sistema» → «Buscar»: lista lo mismo que `pkcon get-updates`; «Actualizar todo» pide la
      contraseña de administrador (polkit), muestra progreso y al final dice si hay que reiniciar.

### Pantalla de inicio y llavero (opcional: `bash scripts/instalar.sh --pantalla-de-inicio`)
- [ ] Al reiniciar aparece la pantalla de Oscar (reloj, usuarios, sesión). Contraseña mala: tiembla y lo dice;
      buena: entra en la sesión elegida. Apagar y reiniciar funcionan.
- [ ] Ajustes → Privacidad dice «Llavero: Activo» y el navegador guarda contraseñas sin pedir otra contraseña.
- [ ] `bash scripts/instalar.sh --quitar-pantalla-de-inicio` y reiniciar: vuelve la pantalla de antes.

### Bloqueo y energía (hyprlock + hypridle)
- [ ] `Super+L`, el botón del candado del centro de control y el menú de Oscar bloquean. Se ve el logo
      de Oscar y se desbloquea con la contraseña del usuario.
- [ ] Ajustes → Bloqueo y reposo → «Bloquear la pantalla tras: 1 min». Sin tocar nada, la pantalla se
      atenúa a los 30 s y se bloquea al minuto.
- [ ] `cat $XDG_RUNTIME_DIR/oscar-os/hypridle.conf` refleja los valores de Ajustes, y cambiarlos reinicia hypridle (`pgrep -a hypridle`).
- [ ] Suspender (cerrar la tapa o `systemctl suspend`): al volver pide la contraseña.

### Portales, polkit y entorno
- [ ] En una app Flatpak (por ejemplo, GIMP desde la tienda), Archivo → Abrir muestra el selector de archivos (portal GTK).
- [ ] `pkexec true` abre la ventana de contraseña del agente de polkit.
- [ ] Compartir pantalla en el navegador (portal de Hyprland).
- [ ] `echo $XDG_CURRENT_DESKTOP` dice `Oscar:Hyprland`.

### Tienda (Flatpak + Flathub)
- [ ] Instalar una app pequeña con barra de progreso, cancelar otra a medias y desinstalar.
- [ ] Una app instalada aparece en el dock o en la barra de órdenes y se abre.

## 5. Si algo falla

- Registro de la sesión Hyprland: `~/.local/state/oscar-os/sesion.log` (y `sesion-anterior.log`).
  Solo lo puede leer tu usuario y no contiene el token de acceso.
- `python3 -m oscard.doctor` dice qué falta y qué paquete lo arregla.
- Para probar oscard sin cerrar la sesión actual: `python3 -m oscard --dev --open` (servicios simulados).
- Desinstalar: `bash scripts/instalar.sh --desinstalar`.
