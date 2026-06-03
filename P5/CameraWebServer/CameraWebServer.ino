#include <prueba_inferencia.h>

#include "esp_camera.h"
#include "img_converters.h"
#include <WiFi.h>
#include "board_config.h"

// Edge Impulse: librería instalada vía "Add .ZIP Library".
#include <prueba_inferencia.h>
#include "edge-impulse-sdk/dsp/image/image.hpp"

const char *ssid = "P6_TDR_ccm004";
const char *password = "1234567890";

void startCameraServer();
void setupLedFlash();
extern "C" void ei_publish_detection(const char *json);  // en app_httpd.cpp

// crop_and_interpolate_rgb888 hace crop + resize IN-PLACE sobre este buffer.
// El crop intermedio (cuando src tiene aspecto distinto al destino) puede
// ser mucho mayor que 96x96. Para QVGA (320x240) crop = 240x240 = 172800 B.
// Reservamos un máximo seguro para QVGA: 320*240*3 = 230400 B.
static const size_t EI_INPUT_BUF_MAX = 320 * 240 * 3;
static uint8_t *ei_input_buf = nullptr;
static const uint32_t INFERENCE_PERIOD_MS = 500;

void setup() {
  Serial.begin(115200);
  Serial.setDebugOutput(true);
  Serial.println();
  Serial.println("===== BOOT =====");

  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.frame_size = FRAMESIZE_QVGA;
  config.pixel_format = PIXFORMAT_JPEG;
  config.grab_mode = CAMERA_GRAB_LATEST;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.jpeg_quality = 12;
  config.fb_count = 2;

  if (!psramFound()) {
    config.frame_size = FRAMESIZE_QQVGA;
    config.fb_location = CAMERA_FB_IN_DRAM;
    config.fb_count = 1;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera init failed: 0x%x\n", err);
    return;
  }

  sensor_t *s = esp_camera_sensor_get();
  if (s->id.PID == OV3660_PID) {
    s->set_vflip(s, 1);
    s->set_brightness(s, 1);
    s->set_saturation(s, -2);
  }
  s->set_framesize(s, FRAMESIZE_QVGA);

  ei_input_buf = (uint8_t *)ps_malloc(EI_INPUT_BUF_MAX);
  if (!ei_input_buf) {
    Serial.println("PSRAM alloc for EI input failed");
    while (true) { delay(1000); }
  }

#if defined(LED_GPIO_NUM)
  setupLedFlash();
#endif

  WiFi.begin(ssid, password);
  WiFi.setSleep(false);
  Serial.print("WiFi connecting");
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("WiFi connected");
    startCameraServer();
    Serial.print("Camera Ready! http://");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("WiFi timeout - sigo sin web, sólo inferencia por Serial");
  }
}

static int ei_image_get_data(size_t offset, size_t length, float *out_ptr) {
  size_t pixel_ix = offset * 3;
  size_t out_ix = 0;
  while (length-- != 0) {
    out_ptr[out_ix++] = (ei_input_buf[pixel_ix + 2] << 16)
                      + (ei_input_buf[pixel_ix + 1] << 8)
                      +  ei_input_buf[pixel_ix];
    pixel_ix += 3;
  }
  return 0;
}

static void run_inference() {
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) { Serial.println("fb_get NULL"); return; }

  uint16_t src_w = fb->width, src_h = fb->height;
  uint8_t *rgb_buf = (uint8_t *)ps_malloc(src_w * src_h * 3);
  if (!rgb_buf) { esp_camera_fb_return(fb); return; }

  bool ok = fmt2rgb888(fb->buf, fb->len, fb->format, rgb_buf);
  esp_camera_fb_return(fb);
  if (!ok) { free(rgb_buf); return; }

  ei::image::processing::crop_and_interpolate_rgb888(
      rgb_buf, src_w, src_h,
      ei_input_buf,
      EI_CLASSIFIER_INPUT_WIDTH,
      EI_CLASSIFIER_INPUT_HEIGHT);
  free(rgb_buf);

  signal_t signal;
  signal.total_length = EI_CLASSIFIER_INPUT_WIDTH * EI_CLASSIFIER_INPUT_HEIGHT;
  signal.get_data = &ei_image_get_data;

  ei_impulse_result_t result = { 0 };
  EI_IMPULSE_ERROR err = run_classifier(&signal, &result, false);
  if (err != EI_IMPULSE_OK) {
    Serial.printf("run_classifier err=%d\n", err);
    return;
  }

  Serial.printf("DSP %d ms | NN %d ms\n",
                result.timing.dsp, result.timing.classification);

  // Publica JSON para el endpoint /detect. Las cajas se devuelven en el
  // sistema de coordenadas 96x96 del modelo; el cliente las escala al
  // tamaño visible del stream usando src_w/src_h.
  char json[1024];
  int n = snprintf(json, sizeof(json),
                   "{\"timing\":{\"dsp\":%d,\"nn\":%d},"
                   "\"src_w\":%d,\"src_h\":%d,\"boxes\":[",
                   result.timing.dsp, result.timing.classification,
                   EI_CLASSIFIER_INPUT_WIDTH, EI_CLASSIFIER_INPUT_HEIGHT);
  bool first = true;
  for (uint32_t i = 0; i < result.bounding_boxes_count && n < (int)sizeof(json) - 2; i++) {
    auto bb = result.bounding_boxes[i];
    if (bb.value < EI_CLASSIFIER_OBJECT_DETECTION_THRESHOLD) continue;
    n += snprintf(json + n, sizeof(json) - n,
                  "%s{\"label\":\"%s\",\"value\":%.2f,\"x\":%u,\"y\":%u,\"w\":%u,\"h\":%u}",
                  first ? "" : ",", bb.label, bb.value,
                  bb.x, bb.y, bb.width, bb.height);
    first = false;
    Serial.printf("  -> %s (%.2f) x=%u y=%u w=%u h=%u\n",
                  bb.label, bb.value, bb.x, bb.y, bb.width, bb.height);
  }
  snprintf(json + n, sizeof(json) - n, "]}");
  ei_publish_detection(json);
  if (first) Serial.println("  -> sin detecciones");
}

void loop() {
  static uint32_t last_run = 0;
  if (millis() - last_run >= INFERENCE_PERIOD_MS) {
    last_run = millis();
    run_inference();
  }
  delay(10);
}
