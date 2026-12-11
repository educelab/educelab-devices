/*
MISHA Arduino program
Author: Reed Terdal
Date: 08/01/2021
*/

// Which LEDs are fitted. Uncomment for VIS-NIR panels, or build with
// -DMISHA_LED_SET_VISNIR (README). Flashing the wrong set lights the wrong LEDs.
// #define MISHA_LED_SET_VISNIR

// Libraries required for operation
#include <SoftPWM.h>
#include <SoftPWM_timer.h>
#include <Adafruit_MCP23X17.h>
#include <Wire.h>
#include <Arduino.h>

// Device identification, reported in response to the "ID" handshake command
#define HW_VERSION  "1.1"
#define SW_VERSION  "2.1.0"

// A band is lit by command key (a wavelength in nm, or a word) and lights
// one or more LED positions, 1 to 16, on both boards.
struct Band {
  int nm;              // wavelength key, or 0 for a word key
  const char *word;    // word key, or NULL
  uint16_t positions;  // bit n-1 is position n
};
#define POSITION(n) (1u << ((n) - 1))

#ifdef MISHA_LED_SET_VISNIR
#define DEVICE_NAME "MISHA LED Panels (VIS-NIR)"
// 1040 nm lights two positions, so it draws about 2 A of the 4 A supply.
const Band BANDS[] = {
  {420, NULL, POSITION(4)},
  {450, NULL, POSITION(5)},
  {470, NULL, POSITION(6)},
  {500, NULL, POSITION(7)},
  {530, NULL, POSITION(8)},
  {560, NULL, POSITION(9)},
  {590, NULL, POSITION(10)},
  {615, NULL, POSITION(11)},
  {630, NULL, POSITION(12)},
  {660, NULL, POSITION(13)},
  {730, NULL, POSITION(14)},
  {850, NULL, POSITION(15)},
  {940, NULL, POSITION(16)},
  {1040, NULL, POSITION(1) | POSITION(2)},
  {0, "WHITE", POSITION(3)},
};
#else
#define DEVICE_NAME "MISHA LED Panels"
const Band BANDS[] = {
  {365, NULL, POSITION(1)},
  {385, NULL, POSITION(2)},
  {395, NULL, POSITION(3)},
  {420, NULL, POSITION(4)},
  {450, NULL, POSITION(5)},
  {470, NULL, POSITION(6)},
  {500, NULL, POSITION(7)},
  {530, NULL, POSITION(8)},
  {560, NULL, POSITION(9)},
  {590, NULL, POSITION(10)},
  {615, NULL, POSITION(11)},
  {630, NULL, POSITION(12)},
  {660, NULL, POSITION(13)},
  {730, NULL, POSITION(14)},
  {850, NULL, POSITION(15)},
  {940, NULL, POSITION(16)},
};
#endif
const int NUM_BANDS = sizeof(BANDS) / sizeof(BANDS[0]);

// What findBand() returns for a key that isn't a band of this LED set.
const int KEY_OFF = -2;      // 0, the 1.0.0 way of saying OFF
const int KEY_UNKNOWN = -3;  // a wavelength this LED set doesn't have
const int KEY_INVALID = -4;  // neither a number nor one of this set's words

// Variables for driving the LEDs
Adafruit_MCP23X17 mcp1;
Adafruit_MCP23X17 mcp2;

// The lit band (an index into BANDS, or NOT_LIT) and its intensity in percent.
// Only one band is lit at a time: they share one PWM output, and each draws
// at least 1 A from a 4 A supply (docs/hardware/misha.md#what-the-firmware-drives).
const int NOT_LIT = -1;
int litBand = NOT_LIT;
int litIntensity = 0;

void setup() {
  // Start the PWM
  SoftPWMBegin();
  SoftPWMSet(3, 0);

  // Set up the Arduinos pins 
  pinMode(4, OUTPUT); // ADDR Pin
  pinMode(7, OUTPUT); // Reset Pin
  
  // Start the Serial interface at 9600 Baud
  Serial.begin(9600);

  // Setup the LED driver
  digitalWrite(4, HIGH); // Set the address high on the board with the Arduino, other is low
  digitalWrite(7, LOW); 
  delay(10);            // Reset the LED driver
  digitalWrite(7, HIGH);
  delay(10);
  
  // Start the LED driver and initalize everything to output 0
  // New Adafruit_MCP23X17 library takes the full 7-bit I2C address.
  // The MCP23017 base address is 0x20; A0/A1/A2 pins add to that.
  // mcp1 has ADDR pin HIGH (A0=1) → 0x21; mcp2 is the slave with A0=0 → 0x20.
  mcp1.begin_I2C(0x21, &Wire);
  mcp2.begin_I2C(0x20, &Wire);
  for(int idx = 0; idx < 16; idx++)
  {
    mcp1.pinMode(idx, OUTPUT);
    mcp2.pinMode(idx, OUTPUT);
    mcp1.digitalWrite(idx, LOW);
    mcp2.digitalWrite(idx, LOW);
  }
  
}

void loop() {
  // Check if a new command is available
  if(Serial.available() > 0)
  {
    String input = Serial.readStringUntil('\n');
    input.trim();
    if(input.length() == 0)
    {
      return;
    }

    // Handshake: let the host confirm which device and versions it's talking to.
    // This is the one command answered with something other than OK/ERR.
    if(input.equalsIgnoreCase("ID") || input == "?")
    {
      Serial.println(DEVICE_NAME "," HW_VERSION "," SW_VERSION);
      return;
    }

    // Every other command gets exactly one reply line, OK or ERR <reason>.
    // Nothing changes unless the reply is OK.
    if(input.equalsIgnoreCase("STATE"))
    {
      Serial.print("OK ");
      if(litBand == NOT_LIT)
      {
        Serial.print(0);
      }
      else if(BANDS[litBand].word != NULL)
      {
        Serial.print(BANDS[litBand].word);
      }
      else
      {
        Serial.print(BANDS[litBand].nm);
      }
      Serial.print(",");
      Serial.println(litIntensity);
      return;
    }
    if(input.equalsIgnoreCase("OFF"))
    {
      turnOffAll();
      Serial.println("OK");
      return;
    }

    // "key,intensity"
    int comma = input.indexOf(',');
    int band = comma < 0 ? KEY_INVALID : findBand(input.substring(0, comma));
    long intensity;
    if(band == KEY_INVALID || !parseNumber(input.substring(comma + 1), intensity))
    {
      Serial.println("ERR invalid command");
      return;
    }
    if(intensity > 100)
    {
      Serial.println("ERR intensity out of range");
      return;
    }
    if(band == KEY_OFF)
    {
      turnOffAll();
      Serial.println("OK");
      return;
    }
    if(band == KEY_UNKNOWN)
    {
      Serial.println("ERR unknown wavelength");
      return;
    }

    if(intensity == 0)
    {
      // Turning off a band that isn't lit leaves the lit one alone.
      if(band == litBand)
      {
        turnOffAll();
      }
    }
    else if(band == litBand)
    {
      // Already lit: only the brightness changes, with no dark gap.
      SoftPWMSetPercent(3, (int)intensity);
      litIntensity = (int)intensity;
    }
    else
    {
      turnOffAll();
      SoftPWMSetPercent(3, (int)intensity);
      for(int idx = 0; idx < 16; idx++)
      {
        if(BANDS[band].positions & (1u << idx))
        {
          mcp1.digitalWrite(idx, HIGH);
          mcp2.digitalWrite(idx, HIGH);
        }
      }
      litBand = band;
      litIntensity = (int)intensity;
    }
    Serial.println("OK");
  }
}

// The index in BANDS of the band a key names, or one of the KEY_ values.
// Words are matched first, ignoring case.
int findBand(String text)
{
  text.trim();
  for(int idx = 0; idx < NUM_BANDS; idx++)
  {
    if(BANDS[idx].word != NULL && text.equalsIgnoreCase(BANDS[idx].word))
    {
      return idx;
    }
  }
  long nm;
  if(!parseNumber(text, nm))
  {
    return KEY_INVALID;
  }
  if(nm == 0)
  {
    return KEY_OFF;
  }
  for(int idx = 0; idx < NUM_BANDS; idx++)
  {
    if(BANDS[idx].word == NULL && BANDS[idx].nm == nm)
    {
      return idx;
    }
  }
  return KEY_UNKNOWN;
}

// Parses a non-negative decimal number of at most 4 digits, with nothing else.
bool parseNumber(String text, long &value)
{
  text.trim();
  if(text.length() == 0 || text.length() > 4)
  {
    return false;
  }
  for(unsigned int idx = 0; idx < text.length(); idx++)
  {
    if(!isDigit(text[idx]))
    {
      return false;
    }
  }
  value = text.toInt();
  return true;
}

void turnOffAll()
{
  // Turns off all LEDs
  litBand = NOT_LIT;
  litIntensity = 0;
  SoftPWMSetPercent(3, 0);
  for(int idx = 0; idx < 16; idx++)
  {
    mcp1.digitalWrite(idx, LOW);
    mcp2.digitalWrite(idx, LOW);
  }
}
