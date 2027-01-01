# NEXORA multimedia engine (early integration)

NEXORA's first generative-media bridge targets **ComfyUI running locally**. It does not download models or include model weights.

## Requirements

- Windows desktop running a local ComfyUI installation at `http://127.0.0.1:8188`.
- A compatible ComfyUI API workflow exported from ComfyUI.
- Image-generation workflows for still images; video workflows and their required custom nodes/models for video.
- Each workflow must contain the literal placeholder `{{PROMPT}}` in its positive text prompt field.

Optional environment variable: `NEXORA_COMFYUI_URL`. The first release intentionally accepts only loopback HTTP addresses; remote hosts are rejected so prompts are not silently sent to a cloud service.

## Workflow preflight compatibility

The local dependency check also reads ComfyUI's `/object_info/{class_type}` schema for each node type and compares its declared required inputs with the supplied API workflow. It reports missing required inputs (including the affected workflow node IDs) separately from node availability. If ComfyUI does not expose a verifiable required-input schema, the result remains unknown and the setup planner requests manual review; it does not mark the workflow ready to test. Missing required inputs are marked as workflow edits.

This is a static preflight only: it does not validate every widget value, linked data type, custom-node version, model architecture, GPU memory requirement, or successful render. A workflow with all visible required inputs present must still be tested in ComfyUI before relying on it.

## Core API

All routes require the NEXORA bearer token:

- `GET /api/v1/media/status` checks whether local ComfyUI is reachable.
- `POST /api/v1/media/jobs` accepts JSON: `{"kind":"image","prompt":"...","workflow":{...}}` (or `"video"`). The workflow is a ComfyUI API-format graph with `{{PROMPT}}` in its positive prompt node.
- `GET /api/v1/media/jobs/{job_id}` checks task status and returns local output metadata.
- `GET /api/v1/media/jobs/{job_id}/outputs/{index}` streams one validated output through the authenticated NEXORA API. The UI previews supported image/video formats and offers a download.

The UI includes a local workflow-profile manager: users can save, list, load, filter by image/video type, and delete their own ComfyUI API workflows in the local SQLite database. It also includes reusable configuration presets for aspect ratio, width, height, steps, CFG, sampler, seed, and (for video) frame count. Presets are validated and stored locally; loading one fills the form only. NEXORA deliberately does not inject these values into arbitrary workflow nodes because node layouts and input names vary. To affect an actual render, the supplied workflow must already use matching settings or be edited in ComfyUI. Profiles are validated before saving and again before submission; the graph must contain 1–500 nodes, each with an inputs object, and the prompt placeholder must be inside node inputs. The creation panel checks engine availability, polls jobs, shows the queue position when ComfyUI exposes it, previews supported outputs, and offers downloads. While a job is running, the UI does not invent a percentage: ComfyUI's basic queue/history endpoints do not provide a dependable per-job completion percentage. It is not a visual graph editor and does not install models or custom nodes. A successful queue response is not proof that a model finished rendering.

## Read-only workflow compatibility inspection

The media studio provides an authenticated `POST /api/v1/media/workflows/inspect` preflight endpoint. It accepts `{"kind":"image","workflow":{...}}` (or `"video"`) and returns a bounded structural report before queueing. The report lists node class types, linked inputs, likely workflow roles (checkpoint loaders, samplers, image/latent inputs, video and output nodes), and model-like string references found in node inputs. It also flags likely external/custom node classes using conservative name heuristics.

This is a static inspection only: it does not execute the graph, contact ComfyUI, inspect the Windows filesystem, verify that a checkpoint or custom node is installed, or guarantee model/version compatibility. A model filename is only a reference found in the workflow. Custom-node candidates are heuristic and may include false positives or miss unusual extensions. The final compatibility check remains loading and running a trusted workflow in the user's local ComfyUI installation. As with all imported ComfyUI workflows, custom nodes are local executable code; only use workflows and extensions from sources you trust.

## Local dependency manager

After a workflow has been inspected, the media studio can run **Comprobar modelos y nodos instalados**. The authenticated `POST /api/v1/media/dependencies/check` endpoint queries only the local ComfyUI API: standard model catalogs such as checkpoints, LoRAs, VAE, diffusion models, ControlNet, embeddings and upscalers, plus `/object_info/{node_class}` for node classes used by the graph. Results distinguish confirmed catalog entries from missing/unverified references and unknown input mappings.

The authenticated endpoint accepts `{"kind":"image","workflow":{...}}` (or `"video"`) and re-validates the raw workflow on the server before querying ComfyUI. The check is read-only. It never downloads weights, installs Python packages, runs custom-node installers, changes ComfyUI files, or queues a generation. A model that is not listed may be stored in a different folder or referenced by a subfolder/name convention. A node exposed by `object_info` is not a guarantee that its dependencies or versions are compatible. The user must review installation instructions and approve any future installation workflow explicitly. Only install models and custom nodes from sources you trust.

## Workflow profiles

Profiles are stored on the same computer in NEXORA's local SQLite database. The profile name is limited to 80 characters and each workflow to 2 MB. Image and video profiles are kept separate. NEXORA validates the JSON graph shape and prompt placeholder, but cannot guarantee that every ComfyUI node, custom node, checkpoint, or model is installed or compatible. Only import workflows from sources you trust: ComfyUI custom nodes execute locally and are outside NEXORA's ability to sandbox.

## Important limits

- Image and video quality depend on the workflow, checkpoint, LoRA/custom nodes, VRAM, and ComfyUI version.
- Video generation can require substantial GPU memory and time.
- NEXORA does not claim to train its own image/video foundation models.
- Requests to ComfyUI do not follow HTTP redirects, preventing a local endpoint from redirecting prompts or generated-file requests to another host.
- No remote API provider is enabled in this stage. Any future cloud provider must be opt-in, disclose data transfer and cost, and keep credentials out of the repository.


## Reusable generation presets and queue status

Configuration presets are separate from workflow profiles and are stored in the local SQLite database. Supported preferences are aspect ratio, width/height (multiples of 64 from 256 to 4096), steps (1–150), CFG (0–30), sampler text, seed (-1 for random or a non-negative integer), and video frame count (1–240). Presets are validated by the local API and can be saved, loaded into the form, filtered by image/video type, and deleted.

These are **preferences, not automatic workflow edits**. ComfyUI API graphs differ by model and custom nodes, so applying a generic width/steps/sampler value to an arbitrary graph could change the wrong node or break it. A future explicit node-mapping feature can connect these fields to selected workflow node IDs and input names.

Task monitoring reads ComfyUI history first and its queue snapshot when a job is not yet in history. It can report queued/running state and queue position when available. It intentionally does not display a fabricated percentage. A running task with no matching queue entry remains reported as running with an unknown position until history confirms completion or failure.


## Explicit preset-to-node mapping

Presets can include an optional `node_mapping` object. Each key is a preset parameter and each value identifies one exact ComfyUI API node and widget input, for example:

```json
{
  "steps": {"node_id": "3", "input": "steps"},
  "cfg": {"node_id": "3", "input": "cfg"},
  "width": {"node_id": "5", "input": "width"}
}
```

The mapping is user-selected, not guessed from node names. The UI lists the node IDs, class types, and input names in the loaded workflow to help create the mapping. Before queueing, NEXORA validates that every mapped node and input exists, that the destination value type is compatible, and that no two settings target the same input. Only those explicitly mapped inputs are changed, on a deep copy of the workflow; the saved source workflow is not modified. Unmapped settings remain descriptive preferences. ComfyUI workflows may use linked inputs, custom node schemas, or nonstandard widget values, so a mapping can still be rejected and must be configured against the actual workflow.


## Visual workflow parameter editor

The media panel now builds a visual selector for each supported preset field (aspect ratio, width, height, steps, CFG, sampler, seed, and video frames). It lists only primitive workflow inputs whose current JSON value has a compatible type: numeric inputs for numeric settings and string inputs for sampler/aspect ratio. Each selector includes an explicit "unassigned" option. Choosing a destination synchronizes the existing advanced JSON mapping field, and loading a preset restores its saved selections. The editor does not infer node meaning from class names and does not change the workflow by itself; only selected mappings are sent to the backend, which repeats existence, type, and duplicate-target validation before queueing. Inputs represented as links/arrays or objects are intentionally omitted from the visual candidate list and can be inspected in the node catalog or handled by an expert workflow edit.


### Mapping preflight review

Before a generation is submitted, the UI reviews every explicit mapping against the currently loaded workflow. It rejects unknown preset keys, malformed destinations, missing nodes or inputs, incompatible current input types, and duplicate destinations. A live preview reports valid destinations or actionable conflicts. For each valid assignment it also displays the current workflow value and the value requested by the preset, and refreshes when either the mapping or a preset field changes. The submit handler blocks queueing when the review finds errors; backend validation remains authoritative and is still performed independently.

## Quick-start parameter templates

The media studio includes editable starting templates for detailed portraits, cinematic landscapes, quick image drafts, cinematic video, and vertical short-form video. A template fills the preference fields only; it does not create or install a ComfyUI workflow, checkpoint, model, or custom node. Users must load a compatible workflow and review its explicit node mappings before submitting. Width and height values are multiples of 64 and remain subject to the same backend validation as manually entered settings. Templates are local UI defaults and do not overwrite saved presets.

## In-app ComfyUI diagnostics

The media studio includes **Diagnóstico local de GPU y modelos**, backed by the authenticated `GET /api/v1/media/diagnostics` endpoint. It queries ComfyUI's `/system_stats` endpoint and the standard local model catalogs for checkpoints, LoRA, VAE, diffusion models, ControlNet, embeddings, and upscalers. The UI reports the devices and VRAM values ComfyUI exposes, catalog counts, and a few filenames as examples.

This diagnostic is read-only. It does not install models or extensions, change ComfyUI settings, or start a generation. Catalog counts can be zero or unavailable when models are stored in alternate folders or when a ComfyUI build does not expose a catalog. Device reporting is not a benchmark and does not prove that a particular workflow fits in available VRAM. A successful diagnostic is not a successful render; the final acceptance check remains one real image job and one real video job on the target Windows machine.

## Guided Windows media setup planner

The media studio includes **Preparar plan de instalación**, backed by the authenticated `POST /api/v1/media/setup/plan` endpoint. It validates the supplied workflow, reuses the local dependency inventory, and produces a workflow-specific checklist for ComfyUI, model files, and node types that could not be confirmed. If all visible dependencies are found, the plan recommends a small test render rather than claiming that generation is already verified.

This feature is deliberately a **read-only preflight**. It does not download installers or model weights, run shell or Python commands, install custom nodes, modify ComfyUI folders, or queue a render. Missing catalog entries are marked for manual review because files may be stored in alternate folders or use different naming conventions. Custom-node classification is heuristic and does not identify a trusted publisher by itself.

For Windows setup, install ComfyUI from its official project documentation, review each model's license and source, and inspect extension source code and compatibility before installing. Restart ComfyUI and run the NEXORA dependency check again. A successful inventory check is only a prerequisite check; it is not a substitute for a test render on the target PC.

The setup response includes `read_only: true` and `installation_performed: false` so the UI can clearly distinguish a preparation plan from an installer. Any future installation feature must use a reviewed allowlist of official sources, verify downloads, show the exact changes, and require explicit confirmation before modifying the PC.

## Windows ComfyUI setup assistant

The Windows desktop build bundles `scripts/setup-media-windows.ps1` and exposes it through the **Abrir asistente de instalación para Windows** button. The user must confirm before NEXORA opens a separate PowerShell window. The script performs a read-only check of Windows version, installed RAM, free space on the system drive, and display adapters. It queries the local ComfyUI `/system_stats` API and the checkpoints, LoRA, VAE, and diffusion-model catalogs when the service responds on `127.0.0.1:8188`; it reports device information and model counts/examples without changing anything. It then asks before opening the official ComfyUI Desktop download page.

The assistant does not download files, install ComfyUI, change drivers, install Python packages, alter execution policy, add custom nodes, or download model weights. The actual ComfyUI installation remains a user-reviewed step on the official publisher page. After installation, start ComfyUI and return to NEXORA to check `/api/v1/media/status`. The PowerShell assistant can also inspect the local ComfyUI API and report which common model catalogs are populated; an empty or unavailable catalog is not proof that a model is absent from every configured search path.

For an AMD Radeon RX 7900 XT/XTX, the assistant calls out the AMD/ROCm route and the `gfx1100` architecture; it explicitly warns against the NVIDIA/CUDA package. The official ComfyUI installation guide currently documents the RX 7900 XT/XTX target and Windows AMD ROCm requirements. Hardware and driver compatibility can change, so the assistant links to the official download and installation documentation rather than pinning an unverified installer URL or silently installing a particular build. The script reports available disk space but does not enforce a fixed minimum because model sizes vary widely.

The desktop bridge launches only the bundled script by an argument list (no shell command construction). It is Windows-only, checks that the script exists, and does not accept a script path from the web UI. The UI asks for confirmation before launching it. The setup assistant is included in the PyInstaller bundle and therefore in the Inno Setup installer.



## Biblioteca de blueprints de workflows

La biblioteca **Explorar biblioteca de workflows** ofrece blueprints declarativos separados por imagen y vídeo. Cada ficha describe familia de modelo, nodos esperados, requisitos y notas de hardware. Son referencias para orientar la creación/importación de un workflow API desde ComfyUI; **no son grafos ejecutables**, no descargan modelos y no afirman compatibilidad certificada. El endpoint autenticado `GET /api/v1/media/workflow-catalog?kind=image|video` devuelve únicamente metadatos. La verificación real sigue siendo cargar el JSON API del usuario y ejecutar el análisis de compatibilidad, la comprobación local de dependencias y finalmente un render de prueba.

En equipos AMD Radeon RX 7900 XTX, la ficha SDXL advierte comenzar con resoluciones moderadas y comprobar el backend AMD/ROCm instalado. La biblioteca no fija un checkpoint concreto ni recomienda descargar pesos sin revisar su procedencia y licencia.


## Historial persistente de generaciones

NEXORA guarda en SQLite local el ID de ComfyUI, tipo, prompt, estado, metadatos de salida y fechas de cada generación. La interfaz consulta `GET /api/v1/media/jobs`, puede recuperar un registro con `GET /api/v1/media/jobs/{job_id}` y quitarlo del historial con `DELETE /api/v1/media/jobs/{job_id}`. El botón **Ver resultado / Actualizar estado** vuelve a consultar ComfyUI y recupera los archivos mediante el endpoint de salida autenticado.

El historial sobrevive al cierre de NEXORA porque se almacena en la base de datos local de la aplicación y conserva como máximo las 200 generaciones más recientes. No copia los archivos multimedia a una carpeta propia: los resultados siguen en las rutas de salida de ComfyUI y deben estar disponibles allí para volver a descargarlos. Si ComfyUI está apagado, NEXORA conserva el registro y el último estado conocido, pero no puede refrescar ni recuperar el archivo. Quitar del historial elimina solo el registro SQLite; no cancela tareas ni borra archivos de ComfyUI.


## Biblioteca multimedia local de NEXORA

La sección **Biblioteca multimedia** permite copiar manualmente una salida terminada de ComfyUI al almacenamiento privado de NEXORA. Cada tarjeta de resultado ofrece **Guardar en biblioteca**; la copia no se realiza automáticamente para evitar ocupar disco sin consentimiento. Los archivos se guardan bajo el directorio de datos de NEXORA en `media_library/images` o `media_library/videos`, y sus metadatos se registran en SQLite. Los nombres físicos son UUID generados por el servidor; no se reutilizan los nombres de archivo recibidos desde ComfyUI.

La API autenticada incluye:

- `GET /api/v1/media/library?kind=image|video&q=texto&limit=50` para filtrar por tipo y buscar literalmente en el prompt o nombre interno.
- `POST /api/v1/media/jobs/{job_id}/import` con `{"output_index":0}` para importar una salida de una generación completada.
- `GET /api/v1/media/library/{asset_id}/file` para recuperar el archivo validado.
- `DELETE /api/v1/media/library/{asset_id}` para eliminar permanentemente el archivo local y su registro.

La importación reutiliza la descarga validada de ComfyUI, admite PNG, JPEG, WebP, GIF, MP4 y WebM, y mantiene el límite de 100 MB por archivo. La API comprueba UUID, extensión/MIME, tipo de medio y contención de ruta; rechaza nombres arbitrarios, rutas fuera de la biblioteca y enlaces simbólicos. Las operaciones requieren el token local de NEXORA. La interfaz permite buscar, filtrar, previsualizar, descargar y eliminar archivos.

La biblioteca es independiente del historial de generaciones: borrar un registro del historial no afecta una copia ya guardada, y eliminar un elemento de la biblioteca no borra el resultado original de ComfyUI. Las copias locales ocupan espacio en el disco y se eliminan solo cuando el usuario confirma la acción. No hay sincronización en la nube ni copia automática entre equipos. El usuario debe mantener espacio disponible y respaldar la carpeta de datos de NEXORA si desea conservar la biblioteca ante una reinstalación o fallo del disco.


### Organización de la biblioteca: favoritos, etiquetas y colecciones

La biblioteca permite marcar archivos como favoritos, asignar hasta 20 etiquetas por archivo (cada una de hasta 30 caracteres) y asociar un archivo a varias colecciones. Las colecciones tienen nombres únicos de hasta 60 caracteres y se guardan localmente. El usuario puede crear y eliminar colecciones; eliminarlas solo quita la agrupación y no borra los archivos. Los cambios de favoritos, etiquetas y colecciones permanecen después de cerrar y volver a abrir NEXORA.

La interfaz ofrece filtros combinables por tipo, texto, colección, etiqueta y favoritos. Los endpoints autenticados adicionales son:

- `GET /api/v1/media/collections` para listar colecciones y el número de archivos asignados.
- `POST /api/v1/media/collections` con `{"name":"Paisajes"}` para crear una colección.
- `DELETE /api/v1/media/collections/{collection_id}` para eliminar la agrupación sin borrar los archivos.
- `POST /api/v1/media/library/{asset_id}/metadata` con `{"is_favorite":true,"tags":["Naturaleza"],"collection_ids":["..."]}` para guardar la organización de un archivo.
- `GET /api/v1/media/library?favorite=true&tag=Naturaleza&collection_id=...` para combinar filtros.

La base de datos migra automáticamente los archivos ya existentes añadiendo el indicador de favorito y el campo de etiquetas, sin eliminar las copias ni los metadatos anteriores. Las asociaciones con colecciones usan tablas relacionadas y se eliminan al borrar el archivo o la colección. Las etiquetas se validan y se normalizan para evitar duplicados que solo difieran en mayúsculas/minúsculas.

## Workflow inicial de imagen sin importar JSON

En el Estudio multimedia, el usuario puede escribir el nombre exacto de un checkpoint que ya esté instalado en ComfyUI y pulsar **Crear workflow inicial de imagen**. NEXORA consulta el catálogo local `/models/checkpoints`; solo genera el grafo si el archivo aparece allí. El endpoint autenticado `GET /api/v1/media/workflows/starter?checkpoint=nombre.safetensors` devuelve un workflow API con nodos estándar de ComfyUI (carga de checkpoint, codificación positiva/negativa, latente, sampler, decodificación y guardado), además de un mapa explícito para resolución, steps, CFG, sampler y seed.

El flujo inicial usa 1024 × 1024, 30 steps, CFG 7 y sampler Euler como valores de partida. Se puede ajustar desde los controles existentes del estudio. El grafo no incluye pesos de modelos ni instala dependencias; tampoco garantiza que cualquier checkpoint sea SDXL o que funcione con el backend AMD de este equipo. El usuario debe analizar compatibilidad y comenzar con una prueba pequeña. La creación del workflow no ejecuta una generación ni confirma calidad, rendimiento o compatibilidad de GPU.

### Descubrimiento de checkpoints y semilla aleatoria

El Estudio multimedia incluye un selector que consulta `GET /api/v1/media/checkpoints` y muestra los nombres que ComfyUI devuelve en su catálogo local `/models/checkpoints`. El servidor filtra entradas con rutas absolutas o segmentos de traversal; la lista es de solo lectura y no descarga modelos. El usuario selecciona un checkpoint detectado y NEXORA crea el workflow inicial estándar. Si ComfyUI no está iniciado, el panel muestra el error en vez de inventar modelos disponibles.

Cuando un preset asigna `seed = -1` a un input de sampler, NEXORA lo sustituye por un entero aleatorio de 64 bits mediante el generador seguro de Python antes de enviar el grafo a ComfyUI. Así evita enviar el valor centinela -1 a un input de semilla que espera un entero no negativo. El workflow original sigue sin modificarse.

### Prueba cinematográfica de un clic

Después de consultar el catálogo local y crear el workflow inicial con un checkpoint detectado, el Estudio multimedia ofrece **Generar imagen de prueba cinematográfica**. El botón rellena un prompt de demostración y solicita confirmación antes de enviar la tarea al endpoint autenticado de generaciones. La tarea se ejecuta únicamente en el ComfyUI local configurado; consume recursos de GPU y no descarga modelos. Si no hay workflow inicial cargado, el botón explica el paso que falta. La acción no certifica calidad ni compatibilidad: el resultado depende del checkpoint, backend AMD, versiones y memoria disponibles.

### Editor local de imágenes

La biblioteca multimedia incluye edición no destructiva de imágenes guardadas: ajuste proporcional dentro de un ancho/alto máximo, rotación en incrementos de 90 grados y exportación PNG, JPEG o WebP con calidad ajustable en el backend. Cada edición genera un archivo nuevo y conserva el original. El endpoint autenticado `POST /api/v1/media/library/{asset_id}/edit` acepta `width`, `height`, `rotation`, `format` y `quality`. Se limita la entrada a 100 MB, la imagen a 16 megapíxeles y cada dimensión solicitada a 4096 px. Pillow se incorpora como dependencia de la aplicación. Esta primera fase no edita vídeo, no aplica retoque generativo ni sustituye un editor profesional.
