# API: reporte centro de contacto (KPIs y CSV)

Cómo obtener por HTTP los KPIs de `GET /api/reporte/centro_de_contacto/` y los CSV de cada tabla de la pantalla `reporte/centro_de_contacto/`.

Los datos salen de `interactions_summary`. El `GET` de KPIs devuelve JSON. Los CSV no viajan en ese JSON: cada tabla se pide con un `POST` que encola la generación y un `GET` posterior que redirige al archivo.

## Autenticación

Estos endpoints usan la **sesión de Django** (`sessionid`), no el token de `POST /api/v1/login`.

1. `GET /accounts/login/` y guardar cookies. La respuesta deja `csrftoken`.
2. `POST /accounts/login/` con `username`, `password` y `csrfmiddlewaretoken` (el mismo valor de la cookie). Enviar la cookie y el header `Referer` apuntando a esa URL de login.
3. En cada `POST` de exportación, repetir la cookie y el header `X-CSRFToken`.

Un `GET` de KPIs o de descarga sin sesión responde **302** hacia `/accounts/login/` (HTML), no un JSON 401. Un `POST` de CSV sin sesión responde **403**.

Roles del `POST` de CSV (`TienePermisoOML`): Administrador, Gerente, Supervisor y Referente. La descarga solo exige estar logueado.

Excepciones que además aceptan `Authorization: Bearer <token>` en el `POST` (la descarga sigue pidiendo sesión):

- `POST /api/v1/exportar_csv_llamadas_atendidas_egresos_centro_contacto/`
- `POST /api/v1/exportar_csv_llamadas_no_atendidas_egresos_centro_contacto/`

## KPIs

```
GET /api/reporte/centro_de_contacto/
```

Cualquier usuario logueado. El alcance depende del perfil:

- Administrador (`get_is_administrador`): sin filtro de campaña. Entran todas las filas de `interactions_summary`, también las de campañas finalizadas o ya inexistentes.
- Resto, con perfil de supervisor: solo las campañas asignadas actuales (activas, pausadas, inactivas y finalizadas).
- Un usuario logueado sin perfil de administrador ni de supervisor no puede resolver el alcance.

### Query

| Parámetro | Obligatorio | Descripción |
|-----------|-------------|-------------|
| `campaign_id` | No | Entero. Si falta o viene vacío, aplica el alcance de arriba. Si no es entero: `400` `{"error":"campaign_id debe ser un entero"}`. |
| `start_date` | No | Inicio inclusive sobre `start_time`. Datetime ISO 8601 **con offset**, por ejemplo `2026-11-01T00:00:00-03:00`. |
| `end_date` | No | Fin inclusive sobre `start_time`. Mismo formato, por ejemplo `2026-11-30T23:59:59-03:00`. |

`django.utils.dateparse.parse_datetime` no acepta una fecha sola (`2026-11-01`). Ese valor se descarta y **no se aplica** el límite: no es un 400. Si se omiten ambas fechas, el cálculo es sobre todo el histórico, no sobre el día de hoy.

Este `GET` no acepta campaña múltiple, grupo, agente, contacto, address, callid, hora ni duración. Esos filtros existen solo en el CSV.

### Respuesta `200`

Porcentajes y promedios son `number` o `null` cuando el denominador es 0. `aht` y `asa` están en segundos. `bot_hours` está en horas.

```json
{
  "contact_rate_pct": 42.5,
  "conversion_rate_pct": 10.0,
  "rpc_pct": 30.0,
  "aht": 95.4,
  "asa": 12.3,
  "abandon_rate_pct": 8.0,
  "expire_rate_pct": 3.0,
  "transfer_rate_pct": 5.0,
  "bot_containment_pct": 20.0,
  "bot_hours": 1.25,
  "totals": {
    "total": 100,
    "total_outbound": 40,
    "outbound_answered": 17,
    "total_inbound": 60,
    "inbound_answered": 45,
    "inbound_abandoned_gt5": 5,
    "inbound_timeout": 2,
    "attended_by_human": 50,
    "sales": 5,
    "answered_agent_gt10": 30,
    "transferred": 4,
    "bot_only": 20,
    "count_agent_gt0": 50,
    "count_asa": 45,
    "sum_agent_duration": 4770.0,
    "sum_wait_conn_duration_asa": 553.5,
    "sum_bot_duration": 4500.0
  }
}
```

| Campo | Cálculo |
|-------|---------|
| `contact_rate_pct` | `outbound_answered / total_outbound * 100`. Atendida = `status` `EXIT_ANSWERED` y `direction` `OUTBOUND`. |
| `conversion_rate_pct` | `sales / attended_by_human * 100`. Venta = `is_sale`. Humano = `agent_duration > 0`. |
| `rpc_pct` | `answered_agent_gt10 / total * 100`. `EXIT_ANSWERED` y `agent_duration > 10` segundos, cualquier dirección. |
| `aht` | Suma de `agent_duration` donde `agent_duration > 0`, dividida por esa cantidad. Segundos. |
| `asa` | Suma de `wait_conn_duration` de entrantes `EXIT_ANSWERED`, dividida por esa cantidad. Segundos. |
| `abandon_rate_pct` | Entrantes con `status` en `EXIT_ABANDON`, `EXIT_TIMEOUT`, `EXIT_HANDOFF_ABANDON`, `EXIT_HANDOFF_TIMEOUT` y `wait_conn_duration > 5`, sobre `total_inbound`. |
| `expire_rate_pct` | Entrantes `EXIT_TIMEOUT` o `EXIT_HANDOFF_TIMEOUT` sobre `total_inbound`. También entran en el numerador de abandono. |
| `transfer_rate_pct` | `is_transferred` sobre `attended_by_human`. |
| `bot_containment_pct` | `bot_duration > 0` y (`agent_duration` nulo o 0) sobre `total`. |
| `bot_hours` | Suma de `bot_duration` (nulos como 0) / 3600. Siempre numérico. |

`totals.sum_*` son las sumas en segundos usadas por `aht`, `asa` y `bot_hours`.

### Ejemplo

```bash
curl -s -b cookies.txt \
  --get "https://HOST/api/reporte/centro_de_contacto/" \
  --data-urlencode "campaign_id=12" \
  --data-urlencode "start_date=2026-11-01T00:00:00-03:00" \
  --data-urlencode "end_date=2026-11-30T23:59:59-03:00"
```

## CSV

La generación corre en un hilo del worker que atendió el `POST`. La respuesta de ese `POST` no contiene el archivo. Hay que consultar la URL de descarga hasta recibir un `302`.

`task_id` lo inventa el cliente (string no vacío, sin `/` ni `..`: se usa en el nombre del archivo). `desde` es las 00:00 y `hasta` las 23:59 de ese día, en la zona horaria de la instancia. El formato es `DD/MM/YYYY`, no ISO.

### 1. Pedir la exportación

```
POST /api/v1/exportar_csv_<tabla>_centro_contacto/
Content-Type: application/json
X-CSRFToken: <csrftoken>
```

Cuerpo mínimo:

```json
{
  "task_id": "rep-001",
  "desde": "01/11/2026",
  "hasta": "30/11/2026"
}
```

Sin `campana`, `grupo_agente` ni `agente`, el alcance es el de todas las campañas visibles del usuario. Equivale a mandar `__all__`, `__all_groups__` y `__all_agents__`.

Respuesta `200`:

```json
{
  "status": "OK",
  "msg": "Exportación de Canalidades por campaña a CSV en proceso.",
  "id": "rep-001"
}
```

Errores `400` (campo `error`): falta `task_id`, faltan fechas, fecha que no es `dd/mm/aaaa`, campaña, grupo o agente inválido o fuera de las campañas visibles, `campana_id` que no está dentro del conjunto ya elegido.

### Filtros opcionales

| Campo | Tipo | Efecto |
|-------|------|--------|
| `campana` | lista de strings | Ids de campaña. `__all__` = todas las visibles. Un id ajeno al usuario es `400`. |
| `incluir_finalizadas` | bool | `true`, `"true"`, `1` o `"1"` incluyen campañas finalizadas en el conjunto visible. Si no, se excluyen. |
| `campana_id` | entero | Recorta a esa campaña. Tiene que pertenecer al conjunto de `campana` / visibles. |
| `grupo_agente` | lista | Ids de grupo, o `__all_groups__`. |
| `agente` | lista | Ids de agente, o `__all_agents__`. Si hay grupo y agente, se intersectan. |
| `contacto_id` | entero | `customer_id` exacto. Un valor no numérico se ignora. |
| `address` | string | `icontains` sobre teléfono, address o username de origen o destino. |
| `callid` | string | `interaction_id` exacto. |
| `hora_desde`, `hora_hasta` | string | `HH:MM` o `HH:MM:SS`, sobre la hora de `start_time`. |
| `duracion_agente_min` | entero > 0 | Mínimo de `agent_duration` en **segundos**. |
| `duracion_bot_min` | entero > 0 | Mínimo de `bot_duration` en **segundos**. |

Las listas pueden ir como array JSON. El nombre `duracion_*_min` es “mínimo”, no “minutos”.

### 2. Descargar

```
GET /reporte/centro_de_contacto/exportar_<tabla>_csv/<task_id>/
```

Misma cookie de sesión.

- `404`: el archivo no existe. Seguir consultando, o cortar por timeout: si la consulta falla, el hilo no escribe el CSV y esta URL queda en 404.
- `302`: listo. `Location` es `/media/reporte_centro_contacto/<prefijo>_<task_id>.csv`.

El archivo queda en el `MEDIA_ROOT` del proceso que generó el `POST`. Los encabezados van en el idioma configurado en esa instancia.

No hace falta el WebSocket de la pantalla. Publica progreso en Redis y no guarda un estado consultable por HTTP.

### Ejemplo

```bash
curl -s -b cookies.txt \
  -H "Content-Type: application/json" \
  -H "X-CSRFToken: $CSRF" \
  -X POST "https://HOST/api/v1/exportar_csv_canalidades_centro_contacto/" \
  -d '{
    "task_id": "rep-001",
    "desde": "01/11/2026",
    "hasta": "30/11/2026",
    "campana": ["__all__"],
    "incluir_finalizadas": false
  }'

curl -s -D - -o /dev/null -b cookies.txt \
  "https://HOST/reporte/centro_de_contacto/exportar_canalidades_csv/rep-001/"
```

Cuando el segundo comando responde `302`, repetirlo con `-L -o canalidades.csv` para guardar el archivo.

### Tablas

El `POST` es `/api/v1/exportar_csv_<post>_centro_contacto/`. El `GET` es `/reporte/centro_de_contacto/exportar_<descarga>_csv/<task_id>/`. El archivo es `/media/reporte_centro_contacto/<prefijo>_<task_id>.csv`.

Ingresos:

| Tabla | `<post>` | `<descarga>` | Prefijo |
|-------|----------|--------------|---------|
| Canalidades por campaña | `canalidades` | `canalidades` | `canalidades_por_campana` |
| Canalidades por hora | `canalidades_por_hora` | `canalidades_por_hora` | `canalidades_por_hora` |
| Canalidades por día | `canalidades_por_dia` | `canalidades_por_dia` | `canalidades_por_dia` |
| Canalidades por mes | `canalidades_por_mes` | `canalidades_por_mes` | `canalidades_por_mes` |
| Llamadas de voz por campaña | `llamadas_voz` | `llamadas_voz` | `llamadas_voz_por_campana` |
| Llamadas por hora | `llamadas_por_hora` | `llamadas_por_hora` | `llamadas_por_hora` |
| Llamadas por día | `llamadas_por_dia` | `llamadas_por_dia` | `llamadas_por_dia` |
| Llamadas por mes | `llamadas_por_mes` | `llamadas_por_mes` | `llamadas_por_mes` |
| Llamadas atendidas | `llamadas_atendidas` | `llamadas_atendidas` | `llamadas_atendidas` |
| Llamadas no atendidas | `llamadas_no_atendidas` | `llamadas_no_atendidas` | `llamadas_no_atendidas` |
| Conversaciones respondidas (WhatsApp) | `conversaciones_respondidas` | `conversaciones_respondidas` | `conversaciones_respondidas` |
| Conversaciones no respondidas (WhatsApp) | `conversaciones_no_respondidas` | `conversaciones_no_respondidas` | `conversaciones_no_respondidas` |
| WhatsApp por campaña | `whatsapp_mensajes_por_campana` | `whatsapp_mensajes_por_campana` | `whatsapp_mensajes_por_campana` |
| WhatsApp por hora | `whatsapp_mensajes_por_hora` | `whatsapp_mensajes_por_hora` | `whatsapp_mensajes_por_hora` |
| WhatsApp por día | `whatsapp_mensajes_por_dia` | `whatsapp_mensajes_por_dia` | `whatsapp_mensajes_por_dia` |
| WhatsApp por mes | `whatsapp_mensajes_por_mes` | `whatsapp_mensajes_por_mes` | `whatsapp_mensajes_por_mes` |

Egresos: el mismo nombre con `_egresos` antes de `_centro_contacto` en el `POST` y `_egresos` antes de `_csv` en el `GET`.

| Tabla | `<post>` | `<descarga>` | Prefijo |
|-------|----------|--------------|---------|
| Canalidades por campaña | `canalidades_egresos` | `canalidades_egresos` | `canalidades_egresos_por_campana` |
| Canalidades por hora | `canalidades_por_hora_egresos` | `canalidades_por_hora_egresos` | `canalidades_por_hora_egresos` |
| Canalidades por día | `canalidades_por_dia_egresos` | `canalidades_por_dia_egresos` | `canalidades_por_dia_egresos` |
| Canalidades por mes | `canalidades_por_mes_egresos` | `canalidades_por_mes_egresos` | `canalidades_por_mes_egresos` |
| Llamadas de voz por campaña | `llamadas_voz_egresos` | `llamadas_voz_egresos` | `llamadas_voz_egresos_por_campana` |
| Llamadas por hora | `llamadas_por_hora_egresos` | `llamadas_por_hora_egresos` | `llamadas_por_hora_egresos` |
| Llamadas por día | `llamadas_por_dia_egresos` | `llamadas_por_dia_egresos` | `llamadas_por_dia_egresos` |
| Llamadas por mes | `llamadas_por_mes_egresos` | `llamadas_por_mes_egresos` | `llamadas_por_mes_egresos` |
| Llamadas atendidas | `llamadas_atendidas_egresos` | `llamadas_atendidas_egresos` | `llamadas_atendidas_egresos` |
| Llamadas no atendidas | `llamadas_no_atendidas_egresos` | `llamadas_no_atendidas_egresos` | `llamadas_no_atendidas_egresos` |
| Conversaciones respondidas | `conversaciones_respondidas_egresos` | `conversaciones_respondidas_egresos` | `conversaciones_respondidas_egresos` |
| Conversaciones no respondidas | `conversaciones_no_respondidas_egresos` | `conversaciones_no_respondidas_egresos` | `conversaciones_no_respondidas_egresos` |
| WhatsApp por campaña | `whatsapp_mensajes_por_campana_egresos` | `whatsapp_mensajes_por_campana_egresos` | `whatsapp_mensajes_por_campana_egresos` |
| WhatsApp por hora | `whatsapp_mensajes_por_hora_egresos` | `whatsapp_mensajes_por_hora_egresos` | `whatsapp_mensajes_por_hora_egresos` |
| WhatsApp por día | `whatsapp_mensajes_por_dia_egresos` | `whatsapp_mensajes_por_dia_egresos` | `whatsapp_mensajes_por_dia_egresos` |
| WhatsApp por mes | `whatsapp_mensajes_por_mes_egresos` | `whatsapp_mensajes_por_mes_egresos` | `whatsapp_mensajes_por_mes_egresos` |

Canalidades por campaña (ingresos) escribe estas columnas: Campaña, Llamadas recibidas, % llamadas atendidas, % llamadas no atendidas, WhatsApp recibidos, % WhatsApp atendidos, % WhatsApp no atendidos, Facebook msn recibidos, % Facebook msn atendidos, % Facebook msn no atendidos, y una fila final `Total`. El resto de las tablas exporta el mismo contenido que se ve en pantalla, con los encabezados traducidos.
