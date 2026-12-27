
// =================================================================
// Otonom Kargo Araci - L298N 12V Guvenli PWM + HC-SR04 Engel Koruma
// Motorlar: ENA=10, IN1=9, IN2=8 (Kanal A) | IN3=7, IN4=6, ENB=5 (Kanal B)
// Mesafe Sensoru (HC-SR04): TRIG=12, ECHO=11, VCC=5V, GND=GND
// =================================================================

#if defined(ARDUINO) && ARDUINO >= 100
#include <Arduino.h>
#elif defined(ARDUINO)
#include <WProgram.h>
#else
// Editor ve IDE (PyCharm / VS Code / CLion) C++ linter hatalarini onlemek icin:
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#ifndef HIGH
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT 0
#endif

#ifndef constrain
#define constrain(amt, low, high)                                              \
  ((amt) < (low) ? (low) : ((amt) > (high) ? (high) : (amt)))
#endif

#ifndef byte
typedef uint8_t byte;
#endif

void pinMode(uint8_t pin, uint8_t mode);
void digitalWrite(uint8_t pin, uint8_t val);
int analogRead(uint8_t pin);
void analogWrite(uint8_t pin, int val);
unsigned long millis(void);
void delay(unsigned long ms);
void delayMicroseconds(unsigned int us);
unsigned long pulseIn(uint8_t pin, uint8_t state, unsigned long timeout = 1000000UL);

class HardwareSerial {
public:
  void begin(unsigned long baud);
  int available(void);
  int read(void);
  size_t print(const char *s);
  size_t print(int v);
  size_t println(const char *s);
  size_t println(int v);
};
extern HardwareSerial Serial;
#endif

// --- FONKSIYON ILERI BILDIRIMLERI (Forward Declarations) ---
void dur();
void processSerial();
void parseAndApplyMotors(char *data);
void setMotors(int leftPwm, int rightPwm);
void updateMotorRamp();
int stepTowards(int current, int target);
void updateUltrasonic();
int readDistanceCm();
void printStatus();

// --- PIN TANIMLAMALARI (6-PIN L298N + HC-SR04) ---
const int ENA = 10;     // Kanal A (Sol Motor) Hiz Kontrolu (Donanimsal PWM)
const int IN1 = 9;      // Kanal A (Sol Motor) Yon 1
const int IN2 = 8;      // Kanal A (Sol Motor) Yon 2
const int IN3 = 7;      // Kanal B (Sag Motor) Yon 1
const int IN4 = 6;      // Kanal B (Sag Motor) Yon 2
const int ENB = 5;      // Kanal B (Sag Motor) Hiz Kontrolu (Donanimsal PWM)

const int TRIG_PIN = 12; // HC-SR04 Trigger Pini
const int ECHO_PIN = 11; // HC-SR04 Echo Pini

// --- HC-SR04 ENGEL KORUMA AYARLARI ---
const unsigned long SENSOR_INTERVAL_MS = 100; // 10 Hz olcum
const unsigned long ECHO_TIMEOUT_US = 12000;  // ~200 cm max menzil (bloklamayi onler)
const int OBSTACLE_STOP_CM = 35;              // <= 35 cm: ileri hareketi durdur (14V hiz payi)
const int OBSTACLE_CLEAR_CM = 45;             // >= 45 cm: engel kalkti (histerezis)
const byte OBSTACLE_CONFIRM_COUNT = 2;        // Gurultu filtresi (2 ardisik okuma)

unsigned long lastSensorTime = 0;
int lastDistanceCm = 999;
bool obstacleBlocked = false;
byte obstacleHitCount = 0;
byte obstacleClearCount = 0;
bool manualMode = false; // 'M' = Manuel (sensor durdurmaz), 'A' = Otonom (sensor aktif)

// --- 12V MOTOR GUVENLIK SINIRLARI (XL4016 = 14.0V ICIN OPTIMIZE) ---
// Donanimsal/yazilimsal guvenli sistem ust siniri (~%86.3 duty cycle -> ~10.2V efektif).
// Hicbir seri komut motorlari bu degerin ustunde (tam 255 / 12V gucte) suremez.
const int MAX_SAFE_PWM = 220;
const unsigned long RAMP_INTERVAL_MS = 20;
const int PWM_RAMP_STEP = 30; // 0 -> 220 seri ve guvenli hizlanma (~145 ms)

// Rampa ve yon gecisi (zero-cross dead-time) durum degiskenleri
int targetLeftPwm = 0;
int targetRightPwm = 0;
int currentLeftPwm = 0;
int currentRightPwm = 0;
unsigned long lastRampTime = 0;

// Seri Iletisim Tamponu: paket formati <sol_pwm,sag_pwm>
char serialBuffer[32];
byte bufferIndex = 0;
bool receivingPacket = false;

// Guvenlik Zamanlayicisi (Watchdog Timer)
unsigned long lastCommandTime = 0;
const unsigned long TIMEOUT_MS =
    1500; // 1.5 saniye veri gelmezse motorlari otomatik durdur

void setup() {
  // Motor kontrol pinlerini cikis yap
  pinMode(ENA, OUTPUT);
  pinMode(IN1, OUTPUT);
  pinMode(IN2, OUTPUT);
  pinMode(IN3, OUTPUT);
  pinMode(IN4, OUTPUT);
  pinMode(ENB, OUTPUT);

  // HC-SR04 mesafe sensoru pinleri
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  digitalWrite(TRIG_PIN, LOW);

  // Baslangicta motorlari tamamen durdur
  dur();

  // Seri iletisimi baslat (Python ile 9600 baud)
  Serial.begin(9600);
  Serial.println("Otonom Kargo Araci 12V Guvenli PID + HC-SR04 Hazir (MAX_PWM=220).");
  lastCommandTime = millis();
  lastRampTime = millis();
  lastSensorTime = millis();
}

void loop() {
  // Python'dan gelen seri paketleri dinle ve isle
  processSerial();

  // HC-SR04 mesafe olcumu ve on engel korumasi (10 Hz)
  updateUltrasonic();

  // Yumusak PWM rampa guncellemesi (L298N ve 12V motor korumasi)
  updateMotorRamp();

  // Guvenlik: Baglanti koparsa veya Python donarsa motorlari durdur
  if (millis() - lastCommandTime > TIMEOUT_MS) {
    dur();
  }
}

// --- SERI PAKET AYRISTIRMA ---
void processSerial() {
  while (Serial.available() > 0) {
    char c = Serial.read();

    // Paket Baslangici
    if (c == '<') {
      bufferIndex = 0;
      receivingPacket = true;
    }
    // Paket Sonu
    else if (c == '>') {
      if (receivingPacket) {
        serialBuffer[bufferIndex] = '\0';
        receivingPacket = false;
        parseAndApplyMotors(serialBuffer);
        lastCommandTime = millis();
      }
    }
    // Veri Karakterlerini Topla
    else if (receivingPacket) {
      if (bufferIndex < sizeof(serialBuffer) - 1) {
        serialBuffer[bufferIndex++] = c;
      }
    }
    // Acil Durdurma Komutu ('B') destegi (aninda fren)
    else if (c == 'B') {
      dur();
      lastCommandTime = millis();
    }
    // Manuel Mod ('M'): Gamepad surusunde mesafe sensoru motorlari durdurmaz
    else if (c == 'M') {
      manualMode = true;
    }
    // Otonom Mod ('A'): Mesafe sensoru on engel korumasi aktif
    else if (c == 'A') {
      manualMode = false;
    }
    // Tani / Durum Sorgusu ('?')
    else if (c == '?') {
      printStatus();
    }
  }
}

void printStatus() {
  Serial.print("STATUS:MAX_PWM=");
  Serial.print(MAX_SAFE_PWM);
  Serial.print(",MODE=");
  Serial.print(manualMode ? "M" : "A");
  Serial.print(",L=");
  Serial.print(currentLeftPwm);
  Serial.print(",R=");
  Serial.print(currentRightPwm);
  Serial.print(",DIST=");
  Serial.print(lastDistanceCm);
  Serial.print(",OBS=");
  Serial.println(obstacleBlocked ? 1 : 0);
}

// --- HC-SR04 MESAFE OLCUMU VE ON ENGEL KORUMASI ---
int readDistanceCm() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  unsigned long duration = pulseIn(ECHO_PIN, HIGH, ECHO_TIMEOUT_US);
  if (duration == 0) {
    return 999; // Menzil disinda (engel yok)
  }
  return (int)(duration / 58UL);
}

void updateUltrasonic() {
  unsigned long now = millis();
  if (now - lastSensorTime < SENSOR_INTERVAL_MS) {
    return;
  }
  lastSensorTime = now;

  int dist = readDistanceCm();
  lastDistanceCm = dist;

  if (dist > 0 && dist <= OBSTACLE_STOP_CM) {
    obstacleClearCount = 0;
    if (obstacleHitCount < OBSTACLE_CONFIRM_COUNT) {
      obstacleHitCount++;
    }
    if (obstacleHitCount >= OBSTACLE_CONFIRM_COUNT) {
      obstacleBlocked = true;
      // Yalnizca OTONOM modda on engel varken ileri hareketi durdur (manuel/gamepad'de durdurma)
      if (!manualMode && ((targetLeftPwm + targetRightPwm) > 0 || (currentLeftPwm + currentRightPwm) > 0)) {
        dur();
      }
    }
  } else if (dist >= OBSTACLE_CLEAR_CM) {
    obstacleHitCount = 0;
    if (obstacleClearCount < OBSTACLE_CONFIRM_COUNT) {
      obstacleClearCount++;
    }
    if (obstacleClearCount >= OBSTACLE_CONFIRM_COUNT) {
      obstacleBlocked = false;
    }
  }
}

// Paket metnini (sol_pwm, sag_pwm) tamsayilara donustur
void parseAndApplyMotors(char *data) {
  int leftPwm = 0;
  int rightPwm = 0;

  if (sscanf(data, "%d,%d", &leftPwm, &rightPwm) == 2) {
    leftPwm = constrain(leftPwm, -MAX_SAFE_PWM, MAX_SAFE_PWM);
    rightPwm = constrain(rightPwm, -MAX_SAFE_PWM, MAX_SAFE_PWM);

    // <0,0> komutu rampa beklemeden aninda durdurur
    if (leftPwm == 0 && rightPwm == 0) {
      dur();
      return;
    }

    // Yalnizca OTONOM modda on engel aktifse ileri hareketi engelle
    if (!manualMode && obstacleBlocked && (leftPwm + rightPwm) > 0) {
      dur();
      return;
    }

    targetLeftPwm = leftPwm;
    targetRightPwm = rightPwm;

    if (millis() - lastRampTime >= RAMP_INTERVAL_MS) {
      updateMotorRamp();
    }
  }
}

// --- YUMUSAK RAMPA VE SIFIR-GECIS (DEAD-TIME) KONTROLU ---
int stepTowards(int current, int target) {
  // Dur komutu her zaman gecikmesiz uygulanir
  if (target == 0) {
    return 0;
  }

  // Yon degisimi: L298N shoot-through ve ters EMK pikini onlemek icin once 0'a in
  if ((current > 0 && target < 0) || (current < 0 && target > 0)) {
    return 0;
  }

  if (current < target) {
    int next = current + PWM_RAMP_STEP;
    return (next > target) ? target : next;
  } else if (current > target) {
    int next = current - PWM_RAMP_STEP;
    return (next < target) ? target : next;
  }
  return current;
}

void updateMotorRamp() {
  unsigned long now = millis();
  if (now - lastRampTime < RAMP_INTERVAL_MS) {
    return;
  }
  lastRampTime = now;

  int nextLeft = stepTowards(currentLeftPwm, targetLeftPwm);
  int nextRight = stepTowards(currentRightPwm, targetRightPwm);

  if (nextLeft != currentLeftPwm || nextRight != currentRightPwm) {
    currentLeftPwm = nextLeft;
    currentRightPwm = nextRight;
    setMotors(currentLeftPwm, currentRightPwm);
  }
}

// --- MOTOR SURME (DIFERANSIYEL HIZ VE GUVENLI PWM) ---
void setMotors(int leftPwm, int rightPwm) {
  // Mutlak guvenlik siniri (-MAX_SAFE_PWM ile +MAX_SAFE_PWM arasi)
  leftPwm = constrain(leftPwm, -MAX_SAFE_PWM, MAX_SAFE_PWM);
  rightPwm = constrain(rightPwm, -MAX_SAFE_PWM, MAX_SAFE_PWM);

  // --- KANAL A (SOL MOTOR): ENA=10 (PWM), IN1=9, IN2=8 ---
  if (leftPwm > 0) {
    digitalWrite(IN1, HIGH);
    digitalWrite(IN2, LOW);
    analogWrite(ENA, leftPwm);
  } else if (leftPwm < 0) {
    digitalWrite(IN1, LOW);
    digitalWrite(IN2, HIGH);
    analogWrite(ENA, abs(leftPwm));
  } else {
    digitalWrite(IN1, LOW);
    digitalWrite(IN2, LOW);
    analogWrite(ENA, 0);
  }

  // --- KANAL B (SAG MOTOR): ENB=5 (PWM), IN3=7, IN4=6 ---
  if (rightPwm > 0) {
    digitalWrite(IN3, HIGH);
    digitalWrite(IN4, LOW);
    analogWrite(ENB, rightPwm);
  } else if (rightPwm < 0) {
    digitalWrite(IN3, LOW);
    digitalWrite(IN4, HIGH);
    analogWrite(ENB, abs(rightPwm));
  } else {
    digitalWrite(IN3, LOW);
    digitalWrite(IN4, LOW);
    analogWrite(ENB, 0);
  }
}

void dur() {
  targetLeftPwm = 0;
  targetRightPwm = 0;
  currentLeftPwm = 0;
  currentRightPwm = 0;
  analogWrite(ENA, 0);
  analogWrite(ENB, 0);
  digitalWrite(IN1, LOW);
  digitalWrite(IN2, LOW);
  digitalWrite(IN3, LOW);
  digitalWrite(IN4, LOW);
}
