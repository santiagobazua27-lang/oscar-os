# Tienda: integración con Flatpak y Flathub

## Modos

`oscard --store auto` (por defecto) elige así:

| Situación | Modo | Catálogo | Operaciones |
|---|---|---|---|
| PyGObject + typelib `Flatpak-1.0` disponibles | `flatpak` | API v2 de Flathub | Reales, con libflatpak |
| Sin libflatpak | `browse` | API v2 de Flathub (solo explorar) + catálogo demo | Desactivadas en Flathub; simuladas en la demo |
| `--store demo` | `demo` | Solo catálogo demo | Simuladas |

La interfaz siempre dice en qué modo está (chip en la cabecera, avisos y textos de los
botones). En la demo todo lleva «DEMO» o «simulación» y las apps tienen identificadores
`org.oscaros.Demo.*`, que no existen en Flathub.

## Catálogo (solo lectura)

Endpoints públicos de `https://flathub.org/api/v2` (esquema en `/api/v2/openapi.json`):

| Uso | Endpoint |
|---|---|
| Portada | `GET /collection/popular`, `/collection/trending`, `/collection/recently-updated` |
| Categoría | `GET /collection/category/{audiovideo,development,…}` |
| Búsqueda | `POST /search?locale=es` con `{"query", "hits_per_page", "page", "filters":[{"filterType":"main_categories","value":"Graphics"}]}` |
| Ficha | `GET /appstream/{app_id}?locale=es` (descripción, capturas, versiones, enlaces) |
| Tamaños y permisos | `GET /summary/{app_id}` |

Las respuestas se guardan en caché en memoria (5–30 min). Las descripciones HTML se
convierten en bloques `p`/`ul`/`ol` de texto; los permisos de Flatpak se resumen en frases
con nivel de riesgo (alto, medio, bajo).

## Operaciones reales (`oscard/store/backend_flatpak.py`)

Se usa la API documentada de libflatpak por introspección, no la línea de órdenes:

| Acción | Llamadas |
|---|---|
| Instalar | `Flatpak.Transaction.new_for_installation(inst)` → `add_install("flathub", "app/<id>/<arch>/stable")` → `run(cancellable)` |
| Desinstalar | `add_uninstall(ref_instalada.format_ref())` |
| Actualizar | `add_update(ref_instalada.format_ref())` |
| Buscar actualizaciones | `Installation.list_installed_refs_for_update()` |
| Abrir | `Installation.launch(id, arch, branch)` |
| Configurar Flathub (usuario) | `Flatpak.Remote.new_from_file("flathub", <flathub.flatpakrepo oficial>)` → `add_remote(if_needed=True)` |

Detalles:

- `set_no_interaction(True)` y `add_default_dependency_sources()`.
- Progreso: señal `new-operation` + `FlatpakTransactionProgress::changed`; el porcentaje
  global se calcula como `(índice + progreso)/total` de las operaciones de la transacción
  (runtimes, extensiones y la app).
- Errores: `operation-error` continúa si el error es `NON_FATAL` y aborta si no; el código
  de `Flatpak.Error` se traduce a un mensaje en español y el mensaje original se guarda
  como «Detalles técnicos».
- Cancelación: `GCancellable.cancel()` desde la API; si la operación ya había terminado
  cuando llegó, se informa de ello en vez de decir «cancelada».
- Nunca se añaden remotos nuevos sin intervención (`add-new-remote` → `False`) ni se
  aceptan cambios de nombre automáticos de apps sin mantenimiento.
- Instalación por defecto para el usuario (`Ajustes → Tienda` permite «Todo el sistema»,
  que usa el helper de sistema de Flatpak y polkit).
- **Verificación**: al terminar `run()`, la operación queda «en verificación». Instalar
  exige que la ref aparezca en las instaladas (y su directorio de despliegue exista);
  desinstalar, que haya desaparecido; actualizar, que el commit desplegado sea el último
  disponible. Solo entonces el estado pasa a `succeeded` y la interfaz muestra
  «Instalada». Si `run()` dice que terminó pero la verificación falla, la operación queda
  como error `verification_failed`.

Las operaciones de un mismo origen se ejecutan en cola, de una en una. Cada instantánea
lleva un número de revisión creciente para que el shell descarte estados antiguos.

## Qué se ha verificado y qué falta

| Parte | Estado |
|---|---|
| Catálogo de Flathub (portada, categorías, búsqueda con filtros, fichas, capturas, tamaños, permisos) | Verificado contra la API real desde Windows |
| Cola, progreso, errores, cancelación, verificación (con el backend simulado) | Verificado en la interfaz y en pruebas automáticas |
| Backend libflatpak | Probado solo contra un doble de su API (`tests/fake_flatpak.py`) |
| libflatpak real (instalar, actualizar, desinstalar, cancelar, polkit) | **Pendiente**: el entorno de desarrollo era Windows sin WSL ni Flatpak |

### Cómo verificar en Linux

```bash
sudo apt install flatpak python3-gi gir1.2-flatpak-1.0     # o el equivalente
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
python3 -m oscard --dev --store flatpak --open
```

1. En la tienda debe verse el chip «Flatpak». Instala una app pequeña (p. ej.
   `org.gnome.Calculator`): debe verse el progreso de cada operación (runtime, app).
2. Comprueba que `flatpak list --user --app` la muestra antes de que la tienda diga «Instalada».
3. Cancela una instalación grande a mitad: la app no debe aparecer instalada.
4. Desconecta la red durante una descarga: debe aparecer el error con detalles.
5. «Buscar actualizaciones» y «Actualizar»; «Desinstalar» con confirmación.
6. `python3 -m unittest tests.test_flatpak_backend` sigue usando el doble; añade una
   prueba de integración real cuando haya una máquina Linux de CI con Flatpak.
