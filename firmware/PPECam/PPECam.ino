/* PPECam — MechDog ESP32-S3 비전 모듈용 영상 송출 펌웨어 (mechdog-ppe-guard)
 *
 * 착용 판정은 PC(guard.py, YOLO)에서 하고, 이 펌웨어는 USB 로 화면을 보내고 카메라 노출/채도만 조절한다.
 *
 * 카메라: 160x120 RGB565 (QQVGA)
 * USB 시리얼 115200 (H 명령으로 2Mbps 전환, 리셋하면 115200)
 *   D            → "RESULT ppecam seq=<n> dropped=<n>"   (연결 확인용)
 *   H            → "BAUD 2000000" 후 2Mbps 로 전환
 *   S            → "FRAME w h len\n" + RGB565 big-endian len 바이트 + "\nEND\n"   (화면 없으면 "NOFRAME")
 *   W reg mask v → 센서 레지스터 쓰기 → "REG r v ret"
 *   G reg        → 센서 레지스터 읽기 → "REGV r v"
 *   GC2145: 0xFE 로 페이지 선택.  P1 0x13 = 자동노출 목표 밝기(기본 64),  P2 0xD1/0xD2 = 채도(기본 48)
 *
 * 핀: Hiwonder MechDog ESP32-S3 비전 모듈 (CAMERA_MODEL_ESP32S3_EYE 계열)
 * 빌드: firmware/README.md
 */
#include "esp_camera.h"
#include "esp_heap_caps.h"

#define PWDN_GPIO_NUM  -1
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM  15
#define SIOD_GPIO_NUM  4
#define SIOC_GPIO_NUM  5
#define Y2_GPIO_NUM    11
#define Y3_GPIO_NUM    9
#define Y4_GPIO_NUM    8
#define Y5_GPIO_NUM    10
#define Y6_GPIO_NUM    12
#define Y7_GPIO_NUM    18
#define Y8_GPIO_NUM    17
#define Y9_GPIO_NUM    16
#define VSYNC_GPIO_NUM 6
#define HREF_GPIO_NUM  7
#define PCLK_GPIO_NUM  13
#define XCLK_FREQ_HZ   15000000

#define CAM_W 160
#define CAM_H 120
#define FRAME_BYTES (CAM_W * CAM_H * 2)

static uint8_t *frame_buf = NULL;        /* 마지막 정상 화면 RGB565 (PSRAM) */
static size_t frame_len = 0;
static SemaphoreHandle_t frame_lock;
static volatile uint32_t frame_no = 0;
static volatile uint32_t dropped = 0;

/* ---------------- 카메라 ---------------- */
static bool camera_init()
{
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM; c.pin_d1 = Y3_GPIO_NUM; c.pin_d2 = Y4_GPIO_NUM; c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM; c.pin_d5 = Y7_GPIO_NUM; c.pin_d6 = Y8_GPIO_NUM; c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM; c.pin_pclk = PCLK_GPIO_NUM; c.pin_vsync = VSYNC_GPIO_NUM; c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM; c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM; c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = XCLK_FREQ_HZ;
  c.frame_size = FRAMESIZE_QQVGA;
  c.pixel_format = PIXFORMAT_RGB565;
  c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.jpeg_quality = 16;
  c.fb_count = 4;
  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("camera init failed 0x%x\n", err);
    return false;
  }
  sensor_t *s = esp_camera_sensor_get();
  Serial.printf("camera PID 0x%x\n", s->id.PID);
  if (s->id.PID == OV3660_PID || s->id.PID == OV2640_PID) s->set_vflip(s, 1);
  else if (s->id.PID == GC0308_PID) s->set_hmirror(s, 0);
  else if (s->id.PID == GC032A_PID) s->set_vflip(s, 1);
  if (s->id.PID == OV3660_PID) s->set_saturation(s, -2);
  return true;
}

/* 가끔(특히 부팅 직후) 화면 위쪽이 줄무늬로 깨짐 → 위쪽 줄의 옆 픽셀 차이(초록)가 비정상적으로 크면 버림 */
static bool frame_corrupt(const uint8_t *buf)
{
  uint32_t sum = 0, n = 0;
  for (int y = 0; y < 48; y += 4) {
    const uint8_t *row = buf + y * CAM_W * 2;
    int prev = -1;
    for (int x = 0; x < CAM_W; x++) {
      uint16_t v = (row[2 * x] << 8) | row[2 * x + 1];
      int g = ((v >> 5) & 0x3F) << 2;
      if (prev >= 0) { sum += abs(g - prev); n++; }
      prev = g;
    }
  }
  return n && (sum / n) > 30;
}

/* 카메라 화면을 쉬지 않고 받아 최신 화면을 복사해 둠 (오래 안 가져가면 화면이 깨짐) */
static void cam_task(void *arg)
{
  while (true) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) { vTaskDelay(pdMS_TO_TICKS(5)); continue; }
    bool full = fb->width == CAM_W && fb->height == CAM_H && fb->len >= FRAME_BYTES;
    if (full && frame_corrupt(fb->buf)) {
      dropped++;
    } else if (full && xSemaphoreTake(frame_lock, pdMS_TO_TICKS(50)) == pdTRUE) {
      memcpy(frame_buf, fb->buf, FRAME_BYTES);
      frame_len = FRAME_BYTES;
      frame_no++;
      xSemaphoreGive(frame_lock);
    }
    esp_camera_fb_return(fb);
    vTaskDelay(1);
  }
}

/* ---------------- USB 명령 ---------------- */
static int usb_read_byte(uint32_t ms)
{
  uint32_t t = millis();
  while (!Serial.available()) {
    if (millis() - t > ms) return -1;
    vTaskDelay(pdMS_TO_TICKS(1));
  }
  return Serial.read();
}

static void usb_task(void *arg)
{
  while (true) {
    int ch = Serial.available() ? Serial.read() : -1;
    if (ch == 'D') {
      Serial.printf("RESULT ppecam seq=%u dropped=%u\n", (unsigned)frame_no, (unsigned)dropped);
    } else if (ch == 'H') {
      Serial.print("BAUD 2000000\n");
      Serial.flush();
      Serial.updateBaudRate(2000000);
    } else if (ch == 'S') {
      if (frame_len && xSemaphoreTake(frame_lock, pdMS_TO_TICKS(500)) == pdTRUE) {
        Serial.printf("FRAME %d %d %u\n", CAM_W, CAM_H, (unsigned)frame_len);
        Serial.write(frame_buf, frame_len);
        Serial.print("\nEND\n");
        xSemaphoreGive(frame_lock);
      } else {
        Serial.print("NOFRAME\n");
      }
    } else if (ch == 'W' || ch == 'G') {
      sensor_t *s = esp_camera_sensor_get();
      if (ch == 'W') {
        int r = usb_read_byte(200), m = usb_read_byte(200), v = usb_read_byte(200);
        if (r < 0 || m < 0 || v < 0 || !s) { Serial.print("REG ERR\n"); }
        else Serial.printf("REG %d %d %d\n", r, v, s->set_reg ? s->set_reg(s, r, m, v) : -99);
      } else {
        int r = usb_read_byte(200);
        if (r < 0 || !s) { Serial.print("REGV ERR\n"); }
        else Serial.printf("REGV %d %d\n", r, s->get_reg ? s->get_reg(s, r, 0xFF) : -99);
      }
    }
    vTaskDelay(pdMS_TO_TICKS(2));
  }
}

void setup()
{
  Serial.begin(115200);
  delay(300);
  frame_buf = (uint8_t *)heap_caps_malloc(FRAME_BYTES, MALLOC_CAP_SPIRAM);
  frame_lock = xSemaphoreCreateMutex();
  if (!frame_buf) Serial.print("PSRAM alloc failed\n");
  if (!camera_init()) {
    while (true) { Serial.print("camera error\n"); delay(2000); }
  }
  Serial.print("PPECam ready 160x120 RGB565\n");
  xTaskCreatePinnedToCore(cam_task, "cam", 4 * 1024, NULL, 7, NULL, 0);
  xTaskCreatePinnedToCore(usb_task, "usb", 4 * 1024, NULL, 6, NULL, 1);
}

void loop()
{
  vTaskDelay(pdMS_TO_TICKS(1000));
}
