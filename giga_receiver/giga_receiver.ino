#include <Arduino_H7_Video.h>
#include <ArduinoGraphics.h>
#include <Font.h>
#include <WiFi.h>
#include <dsi.h>

constexpr char WIFI_SSID[] = "UnoQ-Stream";
constexpr char WIFI_PASSWORD[] = "change-me-strong-password";
IPAddress terminalServer(10, 42, 0, 1);
constexpr uint16_t TERMINAL_PORT = 8080;

constexpr int DISPLAY_WIDTH = 800;
constexpr int DISPLAY_HEIGHT = 480;
constexpr int BODY_X = 16;
constexpr int BODY_Y = 12;
constexpr int CELL_WIDTH = 12;
constexpr int CELL_HEIGHT = 18;
constexpr int MAX_COLUMNS = 63;
constexpr int MAX_ROWS = 25;
constexpr unsigned long IO_TIMEOUT_MS = 3000;
constexpr int OLED_WIDTH = 128;
constexpr int OLED_HEIGHT = 64;
constexpr int OLED_DIN = D11;
constexpr int OLED_CLK = D13;
constexpr int OLED_CS = D4;
constexpr int OLED_DC = D5;
constexpr int OLED_RST = D6;

Arduino_H7_Video Display(DISPLAY_WIDTH, DISPLAY_HEIGHT, GigaDisplayShield);
WiFiClient client;
char cells[MAX_ROWS][MAX_COLUMNS];
uint16_t glyphBuffer[CELL_WIDTH * CELL_HEIGHT];
uint8_t oledBuffer[OLED_WIDTH * OLED_HEIGHT / 8];
long lastEvent = 0;
int cursorColumn = 0;
int cursorRow = 0;

uint16_t rgb565(uint8_t red, uint8_t green, uint8_t blue) {
  return ((red & 0xF8) << 8) | ((green & 0xFC) << 3) | (blue >> 3);
}

void writeDisplayPixel(int x, int y, uint16_t pixel) {
  int physicalX = x;
  int physicalY = y;
  if (Display.isRotated()) {
    physicalX = (DISPLAY_HEIGHT - 1) - y;
    physicalY = x;
  }
  int physicalWidth = dsi_getDisplayXSize();
  int physicalHeight = dsi_getDisplayYSize();
  if (physicalX < 0 || physicalX >= physicalWidth ||
      physicalY < 0 || physicalY >= physicalHeight) {
    return;
  }
  int offset = physicalX + physicalWidth * physicalY;
  ((volatile uint16_t *)dsi_getActiveFrameBuffer())[offset] = pixel;
  ((volatile uint16_t *)dsi_getCurrentFrameBuffer())[offset] = pixel;
}

bool readLine(String &line) {
  line = "";
  unsigned long started = millis();
  while (millis() - started < IO_TIMEOUT_MS) {
    while (client.available()) {
      char c = client.read();
      if (c == '\n') {
        line.trim();
        return true;
      }
      if (c != '\r') {
        line += c;
      }
      started = millis();
    }
    if (!client.connected()) {
      return line.length() > 0;
    }
    delay(1);
  }
  return false;
}

bool consumeHttpHeaders() {
  String line;
  if (!readLine(line) ||
      (!line.startsWith("HTTP/1.0 200") && !line.startsWith("HTTP/1.1 200"))) {
    return false;
  }
  while (readLine(line)) {
    if (line.length() == 0) {
      return true;
    }
  }
  return false;
}

void rasterGlyph(char character, bool cursor) {
  const uint16_t background = rgb565(0, 0, 0);
  const uint16_t foreground = rgb565(40, 255, 100);
  const uint16_t cursorColor = rgb565(0, 155, 118);
  const uint8_t *bitmap = Font_5x7.data[(uint8_t)character];
  if (!bitmap) {
    bitmap = Font_5x7.data[(uint8_t)' '];
  }
  for (int y = 0; y < CELL_HEIGHT; y++) {
    for (int x = 0; x < CELL_WIDTH; x++) {
      glyphBuffer[y * CELL_WIDTH + x] = background;
    }
  }
  for (int row = 0; row < Font_5x7.height; row++) {
    for (int column = 0; column < Font_5x7.width; column++) {
      if (bitmap[row] & (1 << (7 - column))) {
        int x = 1 + column * 2;
        int y = 1 + row * 2;
        glyphBuffer[y * CELL_WIDTH + x] = foreground;
        glyphBuffer[y * CELL_WIDTH + x + 1] = foreground;
        glyphBuffer[(y + 1) * CELL_WIDTH + x] = foreground;
        glyphBuffer[(y + 1) * CELL_WIDTH + x + 1] = foreground;
      }
    }
  }
  if (cursor) {
    for (int x = 1; x < CELL_WIDTH - 1; x++) {
      glyphBuffer[(CELL_HEIGHT - 2) * CELL_WIDTH + x] = cursorColor;
    }
  }
}

void drawCell(int row, int column, char character, bool cursor = false) {
  rasterGlyph(character, cursor);
  for (int y = 0; y < CELL_HEIGHT; y++) {
    for (int x = 0; x < CELL_WIDTH; x++) {
      writeDisplayPixel(BODY_X + column * CELL_WIDTH + x,
                        BODY_Y + row * CELL_HEIGHT + y,
                        glyphBuffer[y * CELL_WIDTH + x]);
    }
  }
}

void drawCursor(bool enabled) {
  drawCell(cursorRow, cursorColumn, cells[cursorRow][cursorColumn], enabled);
}

void clearTerminal() {
  cursorRow = 0;
  cursorColumn = 0;
  for (int row = 0; row < MAX_ROWS; row++) {
    for (int column = 0; column < MAX_COLUMNS; column++) {
      cells[row][column] = ' ';
      drawCell(row, column, ' ');
    }
  }
  drawCursor(true);
}

void redrawBody() {
  for (int row = 0; row < MAX_ROWS; row++) {
    for (int column = 0; column < MAX_COLUMNS; column++) {
      drawCell(row, column, cells[row][column]);
    }
  }
}

void scrollTerminal() {
  for (int row = 0; row < MAX_ROWS - 1; row++) {
    memcpy(cells[row], cells[row + 1], MAX_COLUMNS);
  }
  memset(cells[MAX_ROWS - 1], ' ', MAX_COLUMNS);
  cursorRow = MAX_ROWS - 1;
  redrawBody();
}

void newline() {
  drawCursor(false);
  cursorColumn = 0;
  cursorRow++;
  if (cursorRow >= MAX_ROWS) {
    scrollTerminal();
  }
  drawCursor(true);
}

void putCharacter(uint8_t value) {
  if (value == 0x0C) {
    clearTerminal();
    return;
  }
  if (value == '\n') {
    newline();
    return;
  }
  if (value == '\b') {
    if (cursorColumn > 0) {
      drawCursor(false);
      cursorColumn--;
      cells[cursorRow][cursorColumn] = ' ';
      drawCursor(true);
    }
    return;
  }
  if (value < 32 || value > 126) {
    return;
  }
  drawCursor(false);
  cells[cursorRow][cursorColumn] = (char)value;
  drawCell(cursorRow, cursorColumn, (char)value);
  cursorColumn++;
  if (cursorColumn >= MAX_COLUMNS) {
    newline();
  } else {
    drawCursor(true);
  }
}

void initializeDisplay() {
  Display.beginDraw();
  Display.background(0, 0, 0);
  Display.clear();
  Display.endDraw();
  clearTerminal();
}

void oledCommand(uint8_t value) {
  digitalWrite(OLED_DC, LOW);
  digitalWrite(OLED_CS, LOW);
  oledTransfer(value);
  digitalWrite(OLED_CS, HIGH);
}

void oledData(uint8_t value) {
  digitalWrite(OLED_DC, HIGH);
  digitalWrite(OLED_CS, LOW);
  oledTransfer(value);
  digitalWrite(OLED_CS, HIGH);
}

void oledTransfer(uint8_t value) {
  for (int bit = 7; bit >= 0; bit--) {
    digitalWrite(OLED_CLK, LOW);
    digitalWrite(OLED_DIN, (value & (1 << bit)) ? HIGH : LOW);
    delayMicroseconds(1);
    digitalWrite(OLED_CLK, HIGH);
    delayMicroseconds(1);
  }
}

void oledSetPixel(int x, int y) {
  if (x < 0 || x >= OLED_WIDTH || y < 0 || y >= OLED_HEIGHT) {
    return;
  }
  x = (OLED_WIDTH - 1) - x;
  y = (OLED_HEIGHT - 1) - y;
  oledBuffer[(y / 8) * OLED_WIDTH + x] |= (1 << (y & 7));
}

void oledDrawText(int x, int y, const char *text) {
  while (*text && x <= OLED_WIDTH - 6) {
    const uint8_t *bitmap = Font_5x7.data[(uint8_t)*text++];
    if (!bitmap) {
      bitmap = Font_5x7.data[(uint8_t)' '];
    }
    for (int row = 0; row < Font_5x7.height; row++) {
      for (int column = 0; column < Font_5x7.width; column++) {
        if (bitmap[row] & (1 << (7 - column))) {
          oledSetPixel(x + column, y + row);
        }
      }
    }
    x += 6;
  }
}

void oledPresent() {
  for (int page = 0; page < OLED_HEIGHT / 8; page++) {
    oledCommand(0xB0 + page);
    oledCommand(0x00);
    oledCommand(0x10);
    for (int column = 0; column < OLED_WIDTH; column++) {
      oledData(oledBuffer[page * OLED_WIDTH + column]);
    }
  }
}

void initializeModelDisplay() {
  pinMode(OLED_CS, OUTPUT);
  pinMode(OLED_DC, OUTPUT);
  pinMode(OLED_DIN, OUTPUT);
  pinMode(OLED_CLK, OUTPUT);
  pinMode(OLED_RST, OUTPUT);
  digitalWrite(OLED_CS, HIGH);
  digitalWrite(OLED_CLK, HIGH);
  digitalWrite(OLED_DIN, LOW);
  digitalWrite(OLED_RST, HIGH);
  delay(100);
  digitalWrite(OLED_RST, LOW);
  delay(100);
  digitalWrite(OLED_RST, HIGH);
  delay(100);

  const uint8_t initCommands[] = {
    0xAE, 0x00, 0x10, 0x20, 0x00, 0xFF, 0xA6, 0xA8, 0x3F,
    0xD3, 0x00, 0xD5, 0x80, 0xD9, 0x22, 0xDA, 0x12, 0xDB,
    0x40, 0xAF
  };
  for (uint8_t command : initCommands) {
    oledCommand(command);
  }

  memset(oledBuffer, 0, sizeof(oledBuffer));
  for (int x = 0; x < OLED_WIDTH; x++) {
    oledSetPixel(x, 0);
    oledSetPixel(x, OLED_HEIGHT - 1);
  }
  for (int y = 0; y < OLED_HEIGHT; y++) {
    oledSetPixel(0, y);
    oledSetPixel(OLED_WIDTH - 1, y);
  }
  oledDrawText(5, 7, "LOCAL MODEL");
  oledDrawText(5, 21, "QWEN2.5-0.5B");
  oledDrawText(5, 33, "Q4_K_M");
  oledDrawText(5, 49, "UNO Q ONLINE");
  oledPresent();
}

void connectWifi() {
  while (WiFi.status() != WL_CONNECTED) {
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    delay(3000);
  }
}

bool pollEvents() {
  if (!client.connect(terminalServer, TERMINAL_PORT)) {
    return false;
  }
  client.print("GET /events?after=");
  client.print(lastEvent);
  client.println(" HTTP/1.0");
  client.println("Host: 10.42.0.1");
  client.println("Connection: close");
  client.println();
  if (!consumeHttpHeaders()) {
    client.stop();
    return false;
  }
  String line;
  while (readLine(line)) {
    int separator = line.indexOf('|');
    if (separator <= 0) {
      continue;
    }
    long sequence = line.substring(0, separator).toInt();
    if (sequence <= lastEvent) {
      continue;
    }
    lastEvent = sequence;
    uint8_t value = (uint8_t)strtol(line.substring(separator + 1).c_str(), NULL, 16);
    putCharacter(value);
  }
  client.stop();
  return true;
}

void setup() {
  Serial.begin(115200);
  if (Display.begin()) {
    while (true) {
      delay(1000);
    }
  }
  initializeDisplay();
  initializeModelDisplay();
  connectWifi();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    connectWifi();
  }
  if (!pollEvents()) {
    delay(500);
  } else {
    delay(40);
  }
}
