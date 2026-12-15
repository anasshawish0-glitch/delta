// Hexapod - المشي الأساسي بس (نفس إعدادات ومعايرة كود البوث)
// يوقف، ينتظر شوي، وبعدين يمشي لقدام على طول بالمشية الثلاثية
// board 1 = 0x40   |   board 2 = 0x41
// Tripod A : Leg 1,3,5    Tripod B : Leg 2,4,6

#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>

Adafruit_PWMServoDriver b1 = Adafruit_PWMServoDriver(0x40);
Adafruit_PWMServoDriver b2 = Adafruit_PWMServoDriver(0x41);

// ======== الإعدادات ========

// وضعية الوقوف
const int COXA_MID   = 55;
const int FEMUR_DOWN = 105;
const int TIBIA_DOWN = 65;

// المشية
const int COXA_SWING = 20;    // طول الخطوة
const int FEMUR_LIFT = 45;    // رفع الرجل - مؤكد بالتجربة
const int TIBIA_LIFT = 0;

// السرعة (أصغر = أسرع)
const int MS_LIFT  = 360;
const int MS_SWING = 640;

// التوقيت
const int STARTUP_DELAY = 5000;   // ينتظر بعد ما يوقف وقبل ما يمشي
const int STAND_GAP_MS  = 120;    // بين سيرفو والثاني وقت الوقوف

// اتجاه الـ coxa   +1 يمين   -1 يسار
const int CDIR[6] = { 1, 1, 1, -1, -1, -1 };

// المعايرة   { coxa , femur , tibia }
const int8_t TRIM[6][3] = {
  {   0,   0,  -5 },   // Leg 1
  {   5,   5,  30 },   // Leg 2
  {  10,   5,  15 },   // Leg 3
  {   5,  15,  90 },   // Leg 4
  { -15, -10,  -5 },   // Leg 5
  { -15, -10,  -5 }    // Leg 6
};

// ===========================

// خريطة اللوحات   0=coxa 1=femur 2=tibia
const uint8_t MB[6][3] = {
  { 1, 1, 1 },
  { 1, 1, 1 },
  { 1, 1, 1 },
  { 1, 2, 2 },
  { 2, 2, 2 },
  { 2, 2, 2 }
};

// خريطة القنوات
const uint8_t MC[6][3] = {
  { 10,  9, 11 },
  {  7,  6,  5 },
  {  0,  1,  2 },
  { 15,  1,  3 },
  { 13, 10,  8 },
  {  7,  6,  5 }
};

const uint8_t TA[3] = { 0, 2, 4 };
const uint8_t TB[3] = { 1, 3, 5 };

int cur[6][3];
int tgt[6][3];

void wr(uint8_t l, uint8_t j, int a) {
  a += TRIM[l][j];
  if (a < 0)   a = 0;
  if (a > 180) a = 180;

  int p = map(a, 0, 180, 150, 600);
  if (MB[l][j] == 1) b1.setPWM(MC[l][j], 0, p);
  else               b2.setPWM(MC[l][j], 0, p);
}

// يحرك كل السيرفوهات من مكانها للهدف بنعومة خلال ms
void moveAll(int ms) {
  int steps = ms / 20;
  if (steps < 1) steps = 1;

  int st[6][3];
  for (uint8_t l = 0; l < 6; l++)
    for (uint8_t j = 0; j < 3; j++)
      st[l][j] = cur[l][j];

  for (int s = 1; s <= steps; s++) {
    long p = (long)s * 1000 / steps;
    long e = (p * p / 1000) * (3000 - 2 * p) / 1000;

    for (uint8_t l = 0; l < 6; l++)
      for (uint8_t j = 0; j < 3; j++)
        wr(l, j, st[l][j] + (int)(((long)(tgt[l][j] - st[l][j]) * e) / 1000));

    delay(20);
  }

  for (uint8_t l = 0; l < 6; l++)
    for (uint8_t j = 0; j < 3; j++)
      cur[l][j] = tgt[l][j];
}

void tStand() {
  for (uint8_t l = 0; l < 6; l++) {
    tgt[l][0] = COXA_MID;
    tgt[l][1] = FEMUR_DOWN;
    tgt[l][2] = TIBIA_DOWN;
  }
}

void tLift(const uint8_t *t, bool up) {
  for (uint8_t i = 0; i < 3; i++) {
    uint8_t l = t[i];
    tgt[l][1] = FEMUR_DOWN + (up ? FEMUR_LIFT : 0);
    tgt[l][2] = TIBIA_DOWN + (up ? TIBIA_LIFT : 0);
  }
}

void tCoxa(const uint8_t *t, int dir) {
  for (uint8_t i = 0; i < 3; i++) {
    uint8_t l = t[i];
    tgt[l][0] = COXA_MID + dir * COXA_SWING * CDIR[l];
  }
}

// يوقف سيرفو سيرفو عشان ما يسحب كهرباء كثير مرة وحدة
void standUp() {
  tStand();
  for (uint8_t j = 0; j < 3; j++) {
    for (uint8_t l = 0; l < 6; l++) {
      cur[l][j] = tgt[l][j];
      wr(l, j, tgt[l][j]);
      delay(STAND_GAP_MS);
    }
  }
  Serial.println("STAND");
}

// نص خطوة: الحامل sw يرفع ويتقدم، والحامل sup على الأرض يدف الجسم لقدام
void halfStep(const uint8_t *sw, const uint8_t *sup) {
  tLift(sw, true);
  moveAll(MS_LIFT);

  tCoxa(sw, 1);
  tCoxa(sup, -1);
  moveAll(MS_SWING);

  tLift(sw, false);
  moveAll(MS_LIFT);
}

void setup() {
  Serial.begin(9600);
  delay(2000);
  Serial.println("START");

  Wire.begin();
  b1.begin();
  b1.setPWMFreq(50);
  b2.begin();
  b2.setPWMFreq(50);
  delay(200);

  standUp();

  Serial.println("hold the robot");
  delay(STARTUP_DELAY);
  Serial.println("WALKING");
}

void loop() {
  halfStep(TA, TB);
  halfStep(TB, TA);
}
