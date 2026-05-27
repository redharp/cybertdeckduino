#include <Arduino_LED_Matrix.h>

ArduinoLEDMatrix Matrix;

constexpr int WIDTH = 13;
constexpr int HEIGHT = 8;
uint8_t frame[WIDTH * HEIGHT];
int phase = 0;

void setPixel(int x, int y) {
  if (x < 0 || x >= WIDTH || y < 0 || y >= HEIGHT) {
    return;
  }
  frame[y * WIDTH + x] = 1;
}

void drawFrame(int step) {
  memset(frame, 0, sizeof(frame));

  for (int x = 0; x < WIDTH; x++) {
    setPixel(x, 0);
    setPixel(x, HEIGHT - 1);
  }
  for (int y = 0; y < HEIGHT; y++) {
    setPixel(0, y);
    setPixel(WIDTH - 1, y);
  }

  const int cx = WIDTH / 2;
  const int cy = HEIGHT / 2;
  const int points[][2] = {
    {cx, 1}, {cx + 2, 2}, {cx + 3, cy},
    {cx + 2, HEIGHT - 3}, {cx, HEIGHT - 2},
    {cx - 2, HEIGHT - 3}, {cx - 3, cy}, {cx - 2, 2}
  };

  for (int i = 0; i < 8; i++) {
    int index = (step + i) % 8;
    if (i < 4) {
      setPixel(points[index][0], points[index][1]);
    }
  }

  Matrix.loadPixels(frame, sizeof(frame));
}

void setup() {
  Matrix.begin();
  Matrix.clear();
}

void loop() {
  drawFrame(phase++);
  delay(90);
}
