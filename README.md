# 👁️ CatchEtude

## What this is
CatchEtude es una aplicación de escritorio exclusivo para Windows (PyQt6) que actúa como watchdog/organizador para la carpeta Downloads, arrancando servicios auxiliares (watchdog, character, overworld) y una UI principal para gestionar pendientes y colas.

### Stack
- Language(s): Python (100%)
- Framework / runtime: PyQt6 GUI app (cliente de escritorio Windows)
- Notable libraries (detectadas por imports): watchdog, PyQt6, pywin32 (win32event/win32api), send2trash, tomllib (o tomli si se necesita compatibilidad), plus uso de ctypes para llamadas Win32 nativas.

## How it's organized

La aplicación principal se ejecuta con PyQt6. Las funcionalidades integradas de archivos se encuentran en módulos de la raíz y se ejecutan en el mismo proceso de CatchEtude.

```text
catchetude.pyw           punto de entrada y ciclo de vida de la aplicación
main_window_mgr.py       ventana principal y acciones de usuario
action_panel_mgr.py      acciones contextuales para el archivo seleccionado
action_toolbar.py        barra de acciones nativas
selection_panel_mgr.py   selección y acciones contextuales de subcarpetas
divition_subfolder.py    división de carpetas en subcarpetas
fast_image_viewer.py     visor de imágenes integrado
pdf_task_mgr.py          diálogos y trabajadores de conversión
pdf_tools_mgr.py         operaciones PDF e imágenes
file_conversion_mgr.py   conversiones de imágenes, SVG, audio y Word
service_mgr.py           administración actual de servicios auxiliares
watcher_mgr.py           observador de Downloads
```

## Funcionalidades integradas

Las antiguas funcionalidades de plugins propias de CatchEtude se integran directamente en sus módulos:

- **Divition SubFolder**: acción del menú contextual de subcarpetas. Ejecuta los movimientos mediante un `QThread` del proceso principal.
- **Fast Image Viewer**: acción contextual para imágenes. Reutiliza una ventana dentro del proceso principal y conserva la geometría anterior si existe en `plugins-config`.
- **PDF Tools**: conversiones y operaciones PDF disponibles desde el menú de conversión de la bandeja y desde las acciones contextuales compatibles. Los motores pesados se importan únicamente cuando se solicita una tarea y se ejecutan en un trabajador secundario.

El sistema de plugins ya no se inicializa ni ejecuta plugins durante el arranque. Los archivos heredados del sistema se conservan temporalmente en el repositorio mientras se completa la modernización; su retirada física corresponde a una etapa posterior.

La captura de interfaz permanece en `MainWindow._capture_ui_render()` para uso de desarrollo y no se presenta como una acción para usuarios.

En esta etapa, Character y Overworld todavía se administran mediante sus servicios anteriores. Su integración o retirada, así como la optimización de Watchdog, se realizará en etapas posteriores.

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
