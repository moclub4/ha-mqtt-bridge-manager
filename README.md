# HA MQTT Bridge Manager

**Development prototype v0.1.0 — not yet ready for production.**

A custom Home Assistant integration to publish selected entities to a second MQTT broker using MQTT Discovery.

## Planned workflow

1. Install as a HACS custom repository (type: Integration) on the **source** Home Assistant.
2. Add **HA MQTT Bridge Manager** under Settings → Devices & services.
3. Enter the destination MQTT broker host, port, optional username/password, TLS, and topic prefix.
4. Open **Configure** to select source entities using Home Assistant's entity selector.
5. On the destination Home Assistant, enable its built-in MQTT integration and MQTT Discovery.

No separate custom integration is required on the destination. An existing Mosquitto bridge is optional: direct MQTT connectivity can be used instead.

## Current implementation

- Config flow and options flow for entity selection
- MQTT client with reconnect delays and optional TLS
- MQTT Discovery for `sensor` and `binary_sensor`
- Retained state and availability messages; last-will offline status

## Known limitations — read before testing

- **Untested against a running Home Assistant installation.**
- The current implementation does **not** persist the list of previously published entities across restarts, so deselection cleanup is incomplete.
- Configuration edits to broker credentials require removing/re-adding the integration.
- Only sensors and binary sensors are supported; selecting other domains does not mirror them.
- No connection-test UI, diagnostics, or comprehensive error handling yet.
- Do not use for security-sensitive entities or expose unencrypted MQTT over the public internet.
- The receiving Home Assistant will group mirrored entities under one bridge device; assigning an HA area automatically is not yet implemented.
- Test only on isolated Home Assistant and MQTT instances until these limitations are addressed.

## Next milestones

Persistent discovery cleanup, safe publish lifecycle, diagnostics, translations, automated tests, and HACS validation.
