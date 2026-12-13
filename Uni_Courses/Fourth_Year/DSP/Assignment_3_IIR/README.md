# Secret Knock Infinite Impulse Response Project - Setup Guide

This project showcases the use of IIR filters in removing noise and DC wander from accelerometer data sampled in real time using an Arduino UNO running the Firmata communication protocol.

Then, using the approximately zero-centred filtered signal, predetermined knocking patterns may be recognized by the program!

## YouTube Clips

We filmed two youtube shorts showcasing our project in action:

1. A satirical ad regarding a potential usecase for the project:
https://youtube.com/shorts/0MMKd3kVMX4?feature=share

2. An explanatory demo:
https://youtube.com/shorts/EyqGkso4pHY

## Hardware setup:

Connect three necessary wires from the ArduinoUNO to the ADXL335 Accelerometer, namely:
1. 5V to the accelerometer's Vin
2. GND to the accelerometer's GND
3. A0 to the accelerometer's Zout

Then:
- Attach the accelerometer flat against the surface of the door.
- Connect the Arduino UNO to the computer via USB.

Optionally:
- Connect an external LED to digital pin D8 through a suitable current-limiting resistor (e.g. 330 Ω), with the cathode connected to GND.
- If an ArduinoUNO which does not contain StandardFirmata on it is used, then upload it using the Arduino IDE before running the program.

## Running the program:

first, install the prerequisites:

```bash
python -m pip install numpy scipy matplotlib pyfirmata2
```
Then, ensure the terminal directory matches the extracted project directory.
To run the main program:

```bash
python main.py
```

## Note:

to run the Unit Tests and Benchmarks: respectively, run:

```bash
python Filter_Unit_Tests.py
python Filter_Benchmarks.py
```