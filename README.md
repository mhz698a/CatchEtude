# 👁️ CatchEtude

## What this is
CatchEtude es una aplicación de escritorio exclusiva para Windows (PyQt6) que organiza la carpeta Downloads. Character, Overworld y el visor de registros se ejecutan dentro del proceso principal; Watchdog permanece como monitor auxiliar independiente y ligero.

### Stack
- Language(s): Python (100%)
- Framework / runtime: PyQt6 GUI app (cliente de escritorio Windows)
- Notable libraries (detectadas por imports): watchdog, PyQt6, pywin32 (win32event/win32api), send2trash, tomllib (o tomli si se necesita compatibilidad), plus uso de ctypes para llamadas Win32 nativas.

## How it's organized

La aplicación principal se ejecuta con PyQt6. Las funcionalidades integradas de archivos se encuentran en módulos de la raíz y se ejecutan en el mismo proceso de CatchEtude.

```text
catchetude.pyw           punto de entrada y ciclo de vida de la aplicación
main_window_mgr.py       ventana principal y acciones de usuario
pending_scheduler_mgr.py programador diario de pendientes
settings_dialog.pyw      ajustes generales y programación de pendientes
action_panel_mgr.py      acciones contextuales para el archivo seleccionado
action_toolbar.py        barra de acciones nativas
selection_panel_mgr.py   selección y acciones contextuales de subcarpetas
character_mgr.py         modelo de datos de Character
character_service_mgr.py carga asíncrona Character dentro del proceso principal
character_cache_mgr.py   persistencia de caché de metadatos y estadísticas
character_metadata.py    lectura y formato de metadatos de carpetas
overworld_cache_mgr.py    caché de estadísticas usada por Propiedades
divition_subfolder.py    división de carpetas en subcarpetas
fast_image_viewer.py     visor de imágenes integrado
pdf_task_mgr.py          diálogos y trabajadores de conversión
pdf_tools_mgr.py         operaciones PDF e imágenes
file_conversion_mgr.py   conversiones de imágenes, SVG, audio y Word
service_mgr.py           ciclo de vida de Watchdog y limpieza de helpers heredados
catch_watchdog.pyw       monitor externo sin interfaz gráfica
log_mgr.py               captura local y acotada de registros
log_viewer.py            visor de registros integrado en CatchEtude
watcher_mgr.py           observador de Downloads
```

## Funcionalidades integradas

Las herramientas de archivos se implementan directamente como módulos nativos de CatchEtude:

- **Divition SubFolder**: acción del menú contextual de subcarpetas. Ejecuta los movimientos mediante un `QThread` del proceso principal.
- **Fast Image Viewer**: acción contextual para imágenes. Reutiliza una ventana dentro del proceso principal; si existe, migra la geometría guardada por versiones antiguas en `AppData/CatchEtude/plugins-config` y desde entonces usa `fast-image-viewer.json`.
- **PDF Tools**: conversiones y operaciones PDF disponibles desde el menú de conversión de la bandeja y desde las acciones contextuales compatibles. Los motores pesados se importan únicamente cuando se solicita una tarea y se ejecutan en un trabajador secundario.
- **Settings**: permite elegir Español o English, configurar la programación de pendientes y activar o desactivar la confirmación previa a Undo.
- **Undo seguro**: antes de revertir una operación, muestra el archivo afectado y su miniatura o icono. Respeta el desenfoque activo; la confirmación puede desactivarse desde Settings.
- **Status bar**: aloja a la derecha el control Desenfocar y su nivel de intensidad.
- **Schedule pendings**: la programación diaria y su hora se configuran desde Settings. Cuando llega la hora, CatchEtude pregunta si debe tratar los pendientes; al elegir «No, omitir hoy», no se ejecutan y la consulta se posterga hasta el siguiente día programado. La acción manual de la bandeja sigue disponible independientemente de esta programación.

La infraestructura de extensiones de terceros fue retirada: CatchEtude ya no incluye administrador, host, runner, registry, API, plantillas ni directorio de plugins. Las funcionalidades que permanecen están implementadas en los módulos nativos descritos arriba. No se eliminan configuraciones históricas del usuario; únicamente se conserva la lectura puntual de la geometría antigua del visor para migrarla al archivo propio de la función.

La captura de interfaz permanece en `MainWindow._capture_ui_render()` para uso de desarrollo y no se presenta como una acción para usuarios.

**Character** ya se ejecuta dentro del proceso principal mediante un `QThreadPool` dedicado con un solo trabajador. Los cambios rápidos de año cancelan solicitudes obsoletas; las operaciones de movimiento y eliminación pausan la enumeración; al cerrar la aplicación se cancela y detiene el pool. La caché compartida con Propiedades se conserva. El antiguo proceso `character_service.pyw` y su cliente/servidor IPC fueron retirados. Durante el arranque se mantiene una limpieza de compatibilidad para detener una instancia de ese servicio que haya quedado activa desde una versión anterior.

**Overworld** ya no inicia un proceso ni utiliza IPC: la lista de subcarpetas se obtiene directamente desde `SelectionPanel`. Se conserva `overworld_cache_mgr.py` porque el diálogo de Propiedades lo utiliza para leer y actualizar estadísticas. Durante el arranque, `service_mgr.py` todavía detecta y detiene una instancia antigua de `overworld_service.pyw`; durante el cierre normal ya no espera ese proceso. Watchdog permanece como monitor externo y ligero; la visualización de registros se ejecuta dentro de CatchEtude.

## Endpoint IPC local

CatchEtude puede recibir la ruta de un archivo individual o una carpeta a través
del socket local `CatchEtudeCommandServer`. Los archivos se agregan directamente
a la cola; las carpetas se recorren recursivamente en segundo plano. El cliente
incluido es `send_command.py`.

La especificación del protocolo, los mensajes JSON, las respuestas, los errores
y los ejemplos están en [docs/command-endpoint.md](docs/command-endpoint.md).

## Cómo ejecutarlo (mínimo)
Requiere Python 3.11+
Requisitos detectados: Python en Windows, PyQt6, watchdog, pywin32, send2trash. Las dependencias del proyecto están declaradas en `requirements.txt`.
Comandos mínimos (desde PowerShell/CMD en Windows):
```bash
# intala dependencias primero
pip install -r requirements.txt

# ejecutar la app
python catchetude.pyw
```
Notas: tomllib se usa en config.py (disponible en Python 3.11); para Python <3.11 debe añadirse dependencia tomli o ajustar load_settings.

**NOTA CRITICA**: Este es un proyecto personal de automatización diseñado específicamente para ejecutarse en entornos locales parametrizados.


**Watchdog y registros**: Watchdog permanece como proceso externo, pero ya no crea una aplicación gráfica ni recibe todos los registros de CatchEtude. Se limita a esperar el mutex de la aplicación mediante intervalos Win32 de 250 ms y a iniciar la recuperación ante una terminación inesperada. Conserva un canal IPC local pequeño para responder a `ping` y solicitudes de apagado ordenado; sus diagnósticos propios se guardan en `watchdog.log` con rotación limitada. `LogViewerWindow` ahora pertenece a CatchEtude y consume `log_signals` directamente. El manejador de registros ya no abre sockets ni espera conexiones; el visor agrupa las actualizaciones en lotes de 100 ms, limita su cola pendiente a 2.000 mensajes y conserva un historial de 5.000 entradas. La pestaña de hilos muestra los hilos del proceso principal y etiqueta correctamente la pila configurada, sin presentarla como memoria realmente consumida. Los informes de fallos se incorporan al visor al iniciar la aplicación después de un reinicio.
