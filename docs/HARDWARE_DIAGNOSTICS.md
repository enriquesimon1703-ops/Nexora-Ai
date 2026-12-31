# Diagnóstico de hardware de NEXORA AI

El panel de diagnóstico de la aplicación de escritorio muestra lecturas locales del equipo. No necesita conexión a Internet ni envía estas métricas a un servicio remoto.

## Qué significa cada lectura

- **CPU:** porcentaje de tiempo ocupado calculado a partir de dos muestras consecutivas de los contadores de tiempo del sistema de Windows. La primera lectura aparece como «Midiendo…» porque todavía no existe una muestra anterior.
- **RAM:** memoria física usada y memoria física total, consultadas con la API `GlobalMemoryStatusEx` de Windows.
- **GPU · motor más activo:** consulta el contador de rendimiento `GPU Engine\Utilization Percentage` de Windows. NEXORA agrupa las instancias de procesos que pertenecen al mismo motor y muestra el motor con mayor actividad, limitado al rango 0–100 %. No es una medición de VRAM ni una suma de todos los motores de la tarjeta.
- **No disponible:** Windows no entregó un contador utilizable. NEXORA no sustituye ese dato por una estimación.

La consulta de GPU se almacena en caché durante diez segundos para reducir la carga de consultas. CPU y RAM se actualizan desde el panel aproximadamente cada 2,5 segundos.

## Verificación en Windows

1. Abre NEXORA AI y carga un modelo GGUF local.
2. Abre Ajustes y localiza «Diagnóstico del motor».
3. Compara CPU y RAM con la pestaña Rendimiento del Administrador de tareas.
4. En Administrador de tareas > Rendimiento > GPU, observa el motor que está activo durante una respuesta del modelo.
5. Si GPU aparece como «No disponible», revisa que Windows muestre contadores GPU Engine en el Monitor de rendimiento. La disponibilidad del contador depende del controlador y de la versión de Windows.

## Límites conocidos

- La lectura GPU es actividad de motor reportada por Windows; no confirma por sí sola que las capas del modelo se hayan descargado a la GPU.
- El porcentaje del motor más activo puede diferir del porcentaje global mostrado por algunas herramientas del fabricante.
- La memoria dedicada/compartida de GPU todavía no se muestra.
- La compatibilidad real del backend Vulkan/llama.cpp debe comprobarse en el PC donde se ejecutará NEXORA.


## Comprobación previa de RAM para modelos GGUF

Antes de inicializar un GGUF, NEXORA consulta la RAM física disponible en Windows mediante la API GlobalMemoryStatusEx. Compara ese valor con una estimación conservadora: tamaño del archivo × 1,15 + 1 GiB de margen. Si la RAM disponible queda por debajo, bloquea el inicio y recomienda cerrar aplicaciones o elegir un archivo más pequeño. La estimación es una protección aproximada, no una predicción exacta: el uso real también depende del contexto, la cuantización y el runtime.

La comprobación de VRAM dedicada todavía no está disponible de forma fiable para todos los controladores y fabricantes. NEXORA no interpreta la actividad del motor GPU como memoria libre ni bloquea basándose en una cifra inventada; el backend sigue siendo quien valida la asignación de capas GPU.


## Memoria dedicada y modo GPU automático

NEXORA intenta leer en Windows los contadores `GPU Adapter Memory\Dedicated Usage` y `Dedicated Limit`. El segundo es el presupuesto de memoria dedicado administrado por WDDM, no necesariamente la capacidad física total de la tarjeta. Si Windows no publica ambos contadores para el mismo adaptador, el dato queda como no disponible.

El ajuste `Auto` solicita todas las capas GPU únicamente cuando el backend declara soporte y el presupuesto disponible supera el tamaño del GGUF por 1,10 más una reserva de 2 GiB. Si no puede medir VRAM o no hay margen suficiente, selecciona CPU. Es una regla conservadora de encaje aproximado, no una garantía de carga: el contexto, el formato del modelo y el runtime afectan el consumo. El offload parcial manual sigue disponible.


## Ajustes opcionales del motor llama.cpp

NEXORA serializa las solicitudes de generación que comparten una misma instancia del modelo. Esto evita ejecuciones simultáneas sobre el mismo contexto llama.cpp y mantiene asociadas las métricas a la respuesta correcta. Las solicitudes concurrentes esperan su turno; no se descartan.

- `NEXORA_MODEL_THREADS`: hilos CPU para inferencia. Valor predeterminado `0`, que deja que llama.cpp elija automáticamente. Para fijarlo, usa un entero entre 1 y 256.
- `NEXORA_MODEL_BATCH_SIZE`: tamaño de lote para procesar el prompt. Valor predeterminado `512`; rango permitido de 32 a 2048. Un lote menor puede reducir memoria temporal a costa de procesar prompts más despacio; uno mayor puede acelerar la evaluación del prompt, pero consume más memoria.

Estos controles se leen al iniciar/cargar el modelo. Cambiarlos requiere reiniciar NEXORA o volver a cargar el modelo. No cambian la cuantización, el contexto ni la cantidad de capas GPU seleccionadas. El ajuste de hilos queda en automático por defecto y no se promete una mejora de velocidad sin medirla en el equipo real.
