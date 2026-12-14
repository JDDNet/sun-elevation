# Changelog

All notable changes to this app are listed here, newest first, in the
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) style. Versions follow
[Semantic Versioning](https://semver.org/).

## 0.1.0

### Added

- First release: reads the sun's elevation from `sun.sun` every `interval` seconds (default 60).
- The device **Sun elevation** with the sensor **Elevation**, published over MQTT with discovery (needs the Mosquitto broker app).
- A web UI inside Home Assistant (ingress).
