# Sun elevation

Reads the sun's elevation from Home Assistant's `sun.sun` entity every `interval` seconds and publishes it over MQTT. Through MQTT discovery it creates the device **Sun elevation** with one sensor, **Elevation**, and it shows the latest reading on a status page inside Home Assistant.

## Installation

1. Add this app's repository to Home Assistant: **Settings > Apps > Install app**, then **⋮ > Repositories**, and add `https://github.com/JDDNet/sun-elevation`.
2. Install **Sun elevation** and start it.
3. Check the **Log** tab to see that it started.

## Requirements

An MQTT broker. Install the **Mosquitto broker** app and start it before this app; this app gets its broker address and login from Home Assistant, so there is nothing to configure.

## Configuration

```yaml
log_level: info
interval: 60
```

### Option: `log_level`

How much the app logs: `trace`, `debug`, `info` (the default), `notice`, `warning`, `error` or `fatal`. Use `debug` when you report a problem.

### Option: `interval`

How often, in seconds, the app reads the sun's elevation from Home Assistant: from `10` to `3600`, `60` by default.

## Web UI

Open it with **Open Web UI** on the app page, or turn on **Show in sidebar**. Only administrators see it. It shows the latest elevation, and `status` gives the same as JSON.

## Entities

| Entity | Shows | Unit |
|---|---|---|
| Elevation | The sun's elevation above the horizon (negative below it) | ° |

They appear under **Settings > Devices & services > MQTT** as the device **Sun elevation**. MQTT discovery must be on (it is by default) with the prefix `homeassistant`.

To remove the device after uninstalling the app, delete it on its device page; that also clears its retained discovery message from the broker.

## Permissions

This app uses no permission that lowers its security rating: no host network, no exposed ports (its page is served through ingress), no extra Supervisor role, and no hardware. It reads the `sun.sun` entity through the Core API (`homeassistant_api`, which gives it administrator access to Home Assistant) and gets its MQTT login from the Supervisor (`services: mqtt:need`). It runs under its own AppArmor profile.

## Support

Report problems at https://github.com/JDDNet/sun-elevation/issues.
