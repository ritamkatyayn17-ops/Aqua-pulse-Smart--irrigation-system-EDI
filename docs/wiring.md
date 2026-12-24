# AquaPulse Wiring Guide

Matches the real hardware (from the teammate's video) and the code in `firmware/`.
The ESP32 runs **MicroPython v1.29.0** (edited with Thonny).

## Parts

| Part | Qty | Notes |
|---|---|---|
| ESP32 DevKit | 1 | Probably WROOM (not yet confirmed). If the metal can says **WROVER**, GPIO 16/17 may not be usable: tell the coder |
| DHT11 temperature + humidity sensor | 1 | |
| Resistive soil moisture sensor (with small board) | 3 | One per plant |
| 4-channel relay module (5V) | 1 | Probably active-LOW (LOW = ON); the code handles it |
| 12V DC water pump | 1 | |
| 12V solenoid valve, **normally closed (NC)** | 3 | Prefer "zero pressure" / "direct acting" |
| Buck converter (e.g. LM2596) | 1 | 12V -> 5V |
| 12V power adapter, 2-3 A | 1 | |
| 1N4007 diode | 4 | One across each valve and the pump |
| Tubing, splitter, tank, jumper wires, multimeter | | |

## Pin map (what the code uses)

| What | ESP32 pin | Notes |
|---|---|---|
| Soil sensor 1 (Plant 1) - AO | **GPIO 34** | input-only pin, fine for analog |
| Soil sensor 2 (Plant 2) - AO | **GPIO 35** | input-only pin, fine for analog |
| Soil sensor 3 (Plant 3) - AO | **GPIO 32** | |
| Soil sensors - VCC | **3V3 pin** (always on) | **Never 5V/VIN**: 5V into an analog pin reads 4095 and can damage the ESP32 |
| Soil sensors - GND | GND | |
| DHT11 - DATA | **GPIO 4** | |
| DHT11 - VCC / GND | 3V3 / GND | |
| Relay IN1 -> Valve 1 (Plant 1) | **GPIO 16** | |
| Relay IN2 -> Valve 2 (Plant 2) | **GPIO 17** | |
| Relay IN3 -> Valve 3 (Plant 3) | **GPIO 18** | |
| Relay IN4 -> Pump | **GPIO 19** | |
| Relay module VCC / GND | 5V from buck / GND | |

All soil pins are on ADC1, which keeps working when WiFi is on (ADC2 pins don't).
GPIO 21/22 are free for an OLED later. GPIO 33 is free.

**Sensor power:** the sensors are powered all the time (simplest for now). Resistive
sensors corrode faster this way, so expect to replace the forks after some weeks.
Switching their power from a GPIO is a possible upgrade for the final.

## Power

```
12V adapter (+) --+------------------> Relay COM terminals (all 4)
                  |
                  +--> Buck IN+ --> Buck OUT+ (5.0V) --> ESP32 VIN (5V pin)
                                                    +-> Relay module VCC
12V adapter (-) --> Buck IN- --> Buck OUT- --> ESP32 GND --> Relay GND
                    (ALL grounds connected together)
```

- **Set the buck converter to 5.0V with a multimeter BEFORE connecting the ESP32.**
- **When the ESP32 is on USB (Thonny), disconnect the buck's 5V from VIN.** Never both at once.

## Pump and valves

Use relay terminals **COM + NO** so everything is OFF when unpowered.

```
12V (+) --> Relay COM
            Relay NO --> Valve (+) / Pump (+)
                         Valve (-) / Pump (-) --> 12V (-)
```

Relay 1/2/3 -> Valve 1/2/3, Relay 4 -> Pump.
Put a **1N4007 diode** across each valve and the pump: **stripe to +**.

Watering order (done by the code): open valve -> 0.5 s -> pump ON -> water -> pump OFF -> 0.5 s -> close valve.
One plant at a time. The pump never runs with all valves closed.

## Is each soil sensor really working? (do this first)

`4095` can mean "dry", "unplugged", or "powered from 5V". They look the same, so:

1. Run `firmware/test_hardware.py` in Thonny (see docs/MONDAY.md).
2. Probe in **dry air** -> note the number (expect roughly 3000-4095).
3. Probe in **a glass of water** -> the number **must drop clearly** (expect roughly 1000-2000).
4. If it doesn't change, check AO wire, GND, and that VCC goes to **3V3**.

The two numbers per sensor go into `DRY_RAW` and `WET_RAW` in `firmware/config.py`.
The code treats a reading of 4090+ or 20- as **"check sensor"** and never waters on it.

## Before switching on 12V

- [ ] Buck converter measured at 5.0V
- [ ] All GNDs connected together
- [ ] Soil sensors on 3V3, not 5V
- [ ] Loads on COM + NO
- [ ] Diode across each valve and the pump, stripe to +
- [ ] Pump in water, valves normally closed
- [ ] `TEST_MODE = True` in config.py for the first run (relays never switch)

## If something doesn't work

| Problem | Likely cause |
|---|---|
| ESP32 restarts when a valve clicks | Missing diode or weak power supply |
| Relays click but nothing runs | Wired to NC instead of NO, or no 12V on COM |
| Relays don't click | Relay VCC not 5V, GND not shared, or `TEST_MODE = True` |
| All relays ON at power-up, OFF once code runs | Normal for active-LOW boards before the code starts |
| Relays ON when they should be OFF | Set `RELAY_ACTIVE_LOW = False` in config.py |
| Water only trickles | Valve needs more pressure: use zero-pressure valves |
| Soil stuck at 4095 | AO/VCC loose, probe in air, or VCC on 5V |
| Humidity below 20% | DHT11 out of its reliable range: the server uses weather humidity instead |
