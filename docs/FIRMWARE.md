# Contrato con el firmware

Cualquier dispositivo que pueda hacer un `POST` con JSON sirve: ESP8266, ESP32, un módem SIM7600, una Raspberry Pi... Esta es la "ley" entre el GPS y el servidor.

## Petición

```
POST /api/posicion
Content-Type: application/json
X-API-Key: <clave de ESTE vehículo>
```

```json
{"id":"auto01","lat":-17.999547,"lon":-70.244959,"kmh":32.5,"sats":9,"hdop":0.98,"ts":"2026-10-21T20:13:54Z"}
```

| Campo | Obligatorio | Tipo | Notas |
|---|---|---|---|
| `id` | sí | texto | El id con que se registró el vehículo (letras, números, `-`, `_`; máx. 40) |
| `lat` | sí | número | −90 a 90, grados decimales |
| `lon` | sí | número | −180 a 180, grados decimales |
| `kmh` | no | número | 0 a 400. Menos de `STATIONARY_KMH` se guarda como 0 |
| `sats` | no | entero | Satélites en uso |
| `hdop` | no | número | Precisión; menor es mejor. Mayor a `MAX_HDOP` se descarta |
| `ts` | no | texto | Hora UTC del GPS en ISO 8601 (`...Z`). Si falta o es inválida se usa la hora del servidor |

## Respuestas

| Código | Significa | Qué debe hacer el firmware |
|---|---|---|
| `200` + `"stored": true` | Guardado | Todo bien |
| `200` + `"stored": false` | Punto descartado (0,0 o HDOP alto); ver `reason` | No reintentar |
| `401` | Id o clave incorrectos | Revisar `DEVICE_ID` / `API_KEY`; no reintentar en bucle |
| `403` | Vehículo desactivado | Dejar de enviar |
| `422` | JSON inválido o fuera de rango | Corregir el firmware |
| `-1` / timeout / `5xx` | Sin conexión o servidor caído | Reintentar (el firmware ya reintenta una vez a los 2 s) |

## Añadir un vehículo nuevo (un GPS más)

1. En el servidor: `python -m tools.crear_vehiculo auto02 "Moto roja" --placa XYZ-789`
2. Copia el `DEVICE_ID` y la `API_KEY` que imprime.
3. En `firmware/gps_tracker/gps_tracker.ino` cambia **solo** esas dos líneas (y el WiFi/URL si cambia) y carga el programa en el nuevo ESP.
4. El vehículo aparece en el mapa en cuanto envía su primera posición.

Cada GPS lleva **su propia clave**: si pierdes uno, no comprometes a los demás.

## Recomendaciones de envío

- **Intervalo:** 10–15 s en movimiento está bien. Con módem celular, un intervalo mayor ahorra datos y batería.
- **Solo enviar con fix válido y reciente** (`location.isValid()` y `age() < 3000`), como hace el firmware actual.
- **Hora:** envía siempre `ts` (UTC del GPS). Cuando añadas almacenamiento sin conexión (SD/SPIFFS), los puntos acumulados llegarán con su hora original y el servidor los ordena bien.
- **HTTPS en ESP8266:** funciona (`BearSSL::WiFiClientSecure` + `setInsecure()`), pero el handshake tarda 1–2 s y necesita ~20 KB de RAM libre; sube el CPU a 160 MHz y los timeouts a ~20 s. `setInsecure()` cifra pero **no verifica la identidad** del servidor; para producción usa verificación con huella o certificado raíz.
- **Pines (NodeMCU):** GPS TX → D5 (GPIO14), GPS RX → D6 (GPIO12), alimentación 3V3.
