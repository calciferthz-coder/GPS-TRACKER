// ============================================================
// GPS Tracker - ESP8266 (NodeMCU) + NEO-6M
// Lectura GPS + envio HTTPS (ngrok) o HTTP (red local) al servidor
// de la carpeta app/ (contrato del payload: docs/FIRMWARE.md)
//
// UN FIRMWARE POR VEHICULO: cambia solo DEVICE_ID y API_KEY.
// Crea el vehiculo y obten su clave con:
//   python -m tools.crear_vehiculo auto02 "Nombre"
//
// Librerias (Gestor de librerias de Arduino IDE):
//   - TinyGPSPlus   (Mikal Hart)
//   - ArduinoJson   (Benoit Blanchon) version 7.x
//
// Recomendado: Herramientas -> CPU Frequency -> 160 MHz
// (el codigo tambien intenta subirlo a 160 MHz por software)
//
// Conexiones:
//   GPS TX -> D5 (GPIO14)     GPS RX -> D6 (GPIO12)
//   GPS VCC -> 3V3            GPS GND -> GND
// ============================================================
#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <WiFiClientSecure.h>
#include <SoftwareSerial.h>
#include <TinyGPSPlus.h>
#include <ArduinoJson.h>

// ======================= CONFIGURACION =======================
const char* WIFI_SSID = "Gsar96";
const char* WIFI_PASS = "1234567890";

// 1 = HTTPS hacia ngrok  |  0 = HTTP plano hacia la IP de tu PC (solo red local)
#define USE_HTTPS 1

#if USE_HTTPS
  const char* SERVER_URL = "https://dastardly-hamstring-anyway.ngrok-free.dev/api/posicion";
#else
  const char* SERVER_URL = "http://192.168.43.100:8000/api/posicion";  // IP de tu PC
#endif

const char* DEVICE_ID = "auto01";              // id del vehiculo en el servidor
const char* API_KEY   = "auto123456";  // clave de ESTE vehiculo (la entrega crear_vehiculo)

const unsigned long SEND_INTERVAL   = 15000;   // enviar cada 15 s
const unsigned long RETRY_DELAY_MS  = 2000;    // si un envio falla, reintentar una vez a los 2 s
const unsigned long HTTP_TIMEOUT_MS = 20000;   // el handshake TLS es lento en ESP8266
const unsigned long GPS_MAX_AGE_MS  = 3000;    // dato GPS mas viejo que esto = no valido
// =============================================================

SoftwareSerial gpsSerial(14, 12);   // RX (GPIO14 = D5), TX (GPIO12 = D6)
TinyGPSPlus gps;
unsigned long lastSend = 0;
bool reintentando = false;
unsigned long envios_ok = 0, envios_fallidos = 0;

// ---------- WiFi ----------
void conectarWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.print("Conectando a WiFi");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  unsigned long inicio = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - inicio < 15000) {
    delay(500);
    Serial.print(".");
  }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("\nWiFi OK. IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("\nNo se pudo conectar (se reintentara).");
  }
}

// ---------- Envio ----------
// Devuelve true si el servidor respondio HTTP 200
bool enviarPosicion() {
  // 1) Copiar los datos del GPS de una vez (el envio tarda varios segundos)
  double lat  = gps.location.lat();
  double lon  = gps.location.lng();
  double kmh  = gps.speed.kmph();
  uint32_t sats = gps.satellites.value();
  double hdop = gps.hdop.hdop();

  JsonDocument doc;
  doc["id"]   = DEVICE_ID;
  doc["lat"]  = serialized(String(lat, 6));   // 6 decimales (~0.1 m)
  doc["lon"]  = serialized(String(lon, 6));
  doc["kmh"]  = kmh;
  doc["sats"] = sats;
  doc["hdop"] = hdop;

  if (gps.date.isValid() && gps.time.isValid()) {
    char ts[25];
    snprintf(ts, sizeof(ts), "%04d-%02d-%02dT%02d:%02d:%02dZ",
             gps.date.year(), gps.date.month(), gps.date.day(),
             gps.time.hour(), gps.time.minute(), gps.time.second());
    doc["ts"] = ts;   // hora UTC del satelite
  }

  String cuerpo;
  serializeJson(doc, cuerpo);

  Serial.println();
  Serial.println("========== ENVIO DE POSICION ==========");
  Serial.println("JSON: " + cuerpo);
  Serial.printf("Heap libre antes del POST: %u\n", ESP.getFreeHeap());

  // 2) Preparar el cliente (seguro o plano)
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.setReuse(false);                                   // una conexion por envio
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);

#if USE_HTTPS
  std::unique_ptr<BearSSL::WiFiClientSecure> client(new BearSSL::WiFiClientSecure);
  client->setInsecure();                 // sin validar certificado (OK para pruebas)
  client->setTimeout(HTTP_TIMEOUT_MS);
  bool iniciado = http.begin(*client, SERVER_URL);   // usa el NOMBRE, no la IP (SNI)
#else
  WiFiClient client;
  bool iniciado = http.begin(client, SERVER_URL);
#endif

  if (!iniciado) {
    Serial.println("http.begin() fallo (URL invalida?)");
    return false;
  }

  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-API-Key", API_KEY);
  http.addHeader("ngrok-skip-browser-warning", "1");   // evita la pagina de aviso de ngrok

  // 3) Enviar y medir cuanto tarda
  unsigned long t0 = millis();
  int codigo = http.POST(cuerpo);
  unsigned long dt = millis() - t0;

  Serial.printf("Codigo HTTP: %d  (%lu ms)\n", codigo, dt);
  if (codigo > 0) {
    Serial.println("Respuesta: " + http.getString());
  } else {
    Serial.println("Error HTTP: " + http.errorToString(codigo));
#if USE_HTTPS
    char detalle[100];
    int errTls = client->getLastSSLError(detalle, sizeof(detalle));
    Serial.printf("Error TLS (BearSSL): %d - %s\n", errTls, detalle);
#endif
    Serial.println("Revisa la consola de FastAPI y http://127.0.0.1:4040 (ngrok).");
  }
  http.end();
  Serial.printf("Heap libre despues: %u\n", ESP.getFreeHeap());

  return codigo == 200;
}

// ---------- Arduino ----------
void setup() {
  Serial.begin(115200);
  gpsSerial.begin(9600);

  REG_SET_BIT(0x3ff00014, BIT(0));   // CPU a 160 MHz (handshake TLS mas rapido)

  Serial.println();
  Serial.println("GPS NEO-6M iniciado");
  Serial.printf("CPU: %u MHz | Modo: %s\n", ESP.getCpuFreqMHz(),
                USE_HTTPS ? "HTTPS (ngrok)" : "HTTP local");
  Serial.println("Esperando senal GPS...");

  conectarWiFi();
}

void loop() {
  // 1) Alimentar SIEMPRE el parser del GPS
  while (gpsSerial.available() > 0) {
    gps.encode(gpsSerial.read());
  }

  // 2) Reconectar WiFi si se cayo
  if (WiFi.status() != WL_CONNECTED) {
    conectarWiFi();
  }

  // 3) Cada SEND_INTERVAL, enviar si hay fix valido y reciente
  if (millis() - lastSend >= SEND_INTERVAL) {
    lastSend = millis();

    bool fixValido = gps.location.isValid() && gps.location.age() < GPS_MAX_AGE_MS;
    if (!fixValido) {
      Serial.printf("Sin fix GPS valido (sats: %lu). No se envia.\n",
                    (unsigned long)gps.satellites.value());
    } else if (WiFi.status() == WL_CONNECTED) {
      if (enviarPosicion()) {
        envios_ok++;
        reintentando = false;
      } else {
        envios_fallidos++;
        if (!reintentando) {
          // Primer fallo: reintento rapido (el primer handshake TLS a veces falla)
          reintentando = true;
          lastSend = millis() - SEND_INTERVAL + RETRY_DELAY_MS;
        } else {
          reintentando = false;  // segundo fallo seguido: se espera al intervalo normal
        }
      }
      Serial.printf("Resumen -> OK: %lu | Fallidos: %lu\n", envios_ok, envios_fallidos);
    }
  }
}
