# HA MQTT Bridge Manager

**Development version 0.3.6 — provisional test version; not yet validated for production use.**

A custom Home Assistant integration that publishes selected source entities to a destination MQTT broker via MQTT Discovery. The source integration runs only on the **sending Home Assistant**; the receiving Home Assistant needs its normal MQTT integration and the heartbeat monitoring configuration below.

## Install on the sending Home Assistant

1. Add this repository to HACS as a custom **Integration** repository.
2. Install the integration and restart Home Assistant.
3. Add **HA MQTT Bridge Manager** under Settings → Devices & services.
4. Enter the **destination broker** host, port, credentials, TLS setting and topic prefix (for example `fendt-test`).
5. Select source entities in **Configure**, then optionally assign each entity to a target MQTT Discovery device identifier. To join an existing MQTT device, use its exact MQTT Discovery `device.identifiers` value (for example `fendt_515_sge`).
6. On the destination, enable the MQTT integration and MQTT Discovery.

### Default MQTT device identity (v0.3.4)

In the integration's **Configure** dialog, set **Standardgerätename** and **Standardgerätekennung (MQTT Discovery)**. All entities without individual device mappings use these values. The default name remains `HA MQTT Bridge` and the default identifier remains `ha_bridge_<entry_id>`, preserving existing device associations on upgrade. Each bridge entry has its own entry ID and thus its own default device identity. To attach entities to an existing MQTT Discovery device, enter its exact identifier, e.g. `fendt_515_sge`.

**Caution:** Changing an identifier changes the MQTT device association; the destination may show a new device and leave the old one empty. Renaming only the device name while keeping the identifier is safer. Verify this with a test entity before migrating manual scripts.

Selected entities and target device assignments are stored in the integration options. On reconnection, Discovery and current states are republished. Selected entity states are also refreshed every **5 minutes**, independently of state changes. Previously published Discovery topic paths are saved in Home Assistant storage and removed from the destination broker when entities are deselected, including across source restarts. On clean shutdown the sender attempts to publish retained offline status before disconnecting; unexpected connection loss is covered by MQTT Last Will. Source entities are represented read-only as MQTT sensors or binary sensors; non-native domains are shown as sensors with their original domain and attributes.

## Heartbeat and availability — optional monitoring on destination

The sender publishes a **non-retained** UTC timestamp every **60 seconds** to:

- `<prefix>/bridge/heartbeat` — heartbeat (non-retained)
- `<prefix>/bridge/status` — source connection online/offline (retained; MQTT Last Will)
- `<prefix>/bridge/<entity>/availability` — per-entity source availability (retained)

**Default (no destination automation required):** Every mirrored entity uses only the sender's MQTT connection status and its individual source availability. The integration works immediately without a destination heartbeat sensor or automation. The sender still publishes a heartbeat every 60 seconds.

**Optional extended monitoring:** In the source integration's Configure dialog enable **Zielsystem-Heartbeat-Überwachung voraussetzen (optional)** only after configuring the destination heartbeat sensor and automation below. Then all mirrored entities additionally require `<prefix>/bridge/monitored_status` to be `online`. This topic is published exclusively by the destination.

### 1. Destination: MQTT heartbeat sensor

In the destination Home Assistant's `configuration.yaml` (or its existing `mqtt:` configuration), add:

```yaml
mqtt:
  sensor:
    - name: "Fendt Bridge Heartbeat"
      unique_id: fendt_bridge_heartbeat
      state_topic: "fendt-test/bridge/heartbeat"
      expire_after: 300
      icon: mdi:heart-pulse
```

**Important:** The example uses the Fendt test prefix `fendt-test` and the entity ID `sensor.fendt_bridge_heartbeat`. Both the MQTT sensor and the automation below must use matching names/topics. If `mqtt:` already exists, merge the `sensor:` section into it; do not create a second top-level `mqtt:`. Replace `fendt-test` in every example with the actual sender prefix. Restart the destination Home Assistant after changing YAML. Because the heartbeat is not retained, an old heartbeat is not replayed after a broker or Home Assistant restart.

### 2. Destination: automation for monitored availability

Create an automation on the **destination** (via Settings → Automations → Create → Edit in YAML, or in your automation YAML):

```yaml
alias: Fendt Bridge – Heartbeat availability
description: Set monitored MQTT availability from the destination heartbeat sensor
triggers:
  - trigger: state
    entity_id: sensor.fendt_bridge_heartbeat
  - trigger: homeassistant
    event: start
actions:
  - action: mqtt.publish
    data:
      topic: fendt-test/bridge/monitored_status
      payload: >-
        {{ 'online' if states('sensor.fendt_bridge_heartbeat')
           not in ['unknown', 'unavailable', 'none'] else 'offline' }}
      qos: 1
      retain: true
mode: restart
```

The MQTT sensor becomes unavailable **300 seconds after the last received heartbeat** (not 300 seconds after the sender disconnects, so the remaining time depends on the last heartbeat). Its state change triggers the automation, which publishes retained `offline`. When fresh heartbeats resume, the sensor updates and the automation publishes `online`. The Home Assistant start trigger re-evaluates the status after a destination restart.

**Fail-safe note:** If the destination Home Assistant itself is down, it cannot evaluate a timeout. On restart, the automation updates the retained monitored status. An old retained `online` value may persist while the destination is offline; this is a limitation of a monitor implemented in Home Assistant rather than in the MQTT broker.

### 3. Destination: initial status and verification

Before relying on the monitored status, ensure the destination automation has run. You can manually run the automation once; it should publish `offline` until a fresh heartbeat arrives. In MQTT's **Listen to a topic** tool, subscribe to `fendt-test/bridge/#` and check for:

- `heartbeat`: new UTC timestamp every 60 seconds
- `monitored_status`: `online` while heartbeats arrive, `offline` after 5 minutes without them
- `status`: `offline` if the MQTT Last Will is triggered or the sender shuts down cleanly

All mirrored entities should become **Unavailable** when `monitored_status` is `offline` **and the sender's optional monitoring setting is enabled**. Without that setting, this topic does not affect mirrored entities. The source entity's own availability remains independent.

### Troubleshooting: mirrored entities suddenly become unavailable

If an entity displays **Unavailable** immediately after enabling **Zielsystem-Heartbeat-Überwachung voraussetzen (optional)**, inspect the destination's MQTT Discovery configuration. The sender sets `availability_mode: all`; therefore all three availability conditions must be `online`:

| MQTT topic | Publisher | Meaning |
| --- | --- | --- |
| `<prefix>/bridge/status` | Sender | Bridge connection is online |
| `<prefix>/bridge/monitored_status` | Destination automation | Heartbeat is fresh |
| `<prefix>/bridge/<entity>/availability` | Sender | Original entity is available |

A missing `monitored_status` topic is **not** equivalent to `online`. Do **not** permanently set this topic to `online` by hand: that bypasses the timeout protection. First confirm that the destination heartbeat sensor is receiving timestamps, then save/enable the automation and verify it publishes a retained `online` or `offline` payload. Only then enable the optional sender setting. To recover quickly while configuring the destination, temporarily disable the sender setting.

For a safe functional test, observe a heartbeat timestamp changing roughly once a minute and check `monitored_status`. To test the timeout, interrupt **only the sender's heartbeat publishing** in a controlled environment and allow at least 300 seconds after the last received heartbeat. A full sender disconnection can make entities unavailable earlier through `bridge/status` and therefore does not, by itself, prove the heartbeat timeout works. Check that normal availability returns after heartbeats resume.

### Verified development setup and test scope

The initial Fendt test uses a **mobile/source Home Assistant OS** instance and a separate **home/destination Home Assistant** with its MQTT broker. The integration runs on the mobile instance and connects directly to the destination broker. Test configuration: topic prefix `fendt-test`, destination heartbeat entity `sensor.fendt_bridge_heartbeat`, and destination MQTT Discovery device **Fendt-Test**. The source entity `sensor.dienste_rutx50_internal_modem_netzanbieter` was observed on the destination with state `Telekom.de`; `sensor.backup_backup_manager_state` was observed with state `idle`. Consecutive heartbeat timestamps at 60-second intervals were also observed.

During setup, enabling optional destination monitoring before the destination automation published `monitored_status` made the mirrored sensor unavailable; publishing `online` to that topic restored availability. This confirms the availability dependency, **not** yet a complete end-to-end five-minute outage/recovery test. The temporary manually retained test value was subsequently removed; the correct long-term source for `monitored_status` is the destination automation.

**Outstanding verification:** an actual heartbeat timeout and recovery, a destination restart, a sender/router outage, MQTT retained-message cleanup in varied configurations, and behaviour across prolonged connection loss. Do not treat these as completed automated tests.

### Migration from earlier versions

Version 0.3.3 makes the monitored availability condition opt-in. Versions 0.3.1–0.3.2 required it unconditionally. **Only if enabling optional destination monitoring**, install the destination heartbeat sensor and automation first, otherwise mirrored entities will become unavailable until the destination publishes `online`. With the option disabled, no destination automation is necessary. The sender republishes Discovery when connected. Test restart, router disconnect and recovery before production use.

### Full bridge removal (v0.3.6)

Deleting the entire integration entry now connects to the configured MQTT broker and clears the retained Discovery configuration and per-entity state, attributes and availability topics tracked in the bridge's persistent discovery store. This is different from disabling the entry, which intentionally leaves Discovery records intact. Cleanup requires broker connectivity and valid credentials; if it fails, check the source Home Assistant logs and manually clear the exact retained topics if necessary. Entries deleted before v0.3.6 cannot be cleaned retroactively because their configuration and stored topic index may already be gone.

## Current limitations

- Read-only state transfer; remote commands are not implemented.
- Most non-sensor domains are represented as MQTT sensors, not native controllable entities.
- Discovery cleanup persists across restarts for entries first published by this version; retained entries from older versions that were already forgotten cannot be identified automatically.
- The 5-minute refresh interval is currently fixed, not yet configurable.
- If you change the topic prefix, old retained state topics under the previous prefix may need manual cleanup.
- No comprehensive automated test suite or HACS validation yet. The initial Fendt integration checks are manual and do not establish production readiness.
- Do not expose unencrypted MQTT to the public internet.

## Migration from the earlier manual Fendt MQTT scripts

**Do not delete the manual scripts before verifying the new integration.** The old scripts use separate MQTT Discovery identifiers/topics; installing the bridge does not automatically remove their retained discovery configurations or Home Assistant entities.

1. Optionally configure the destination heartbeat sensor and automation above. If you do, enable the destination-monitor option on the sender and confirm `<prefix>/bridge/monitored_status` becomes `online`. Otherwise leave the option off.
2. Install the current development version (v0.3.6) on the mobile/source Home Assistant and restart it. Add the integration, configure the destination broker, and select **one test entity** first. For an existing Fendt device use the existing device identifier `fendt_515_sge`.
3. Confirm on the destination that the test entity updates immediately on change, refreshes after five minutes, and becomes unavailable when its source entity is unavailable. Test router loss for at least five minutes and restoration.
4. Add the remaining desired entities in the bridge options. Confirm their values, attributes, and target device assignments.
5. **Only then** disable the earlier manual publishing automations/scripts on the mobile Home Assistant (including the old `script.fendt_mqtt_discovery`, state-change and periodic publishing automations). Keep a backup of `/config/fendt_sensors.yaml` and related YAML until tests pass. Remove references to these files from `configuration.yaml` only after checking no other automation uses them.
6. Remove old MQTT Discovery retained configs on the **destination broker** only after identifying the exact old topics (for example `homeassistant/<component>/fendt/<id>/config`). Clearing a retained Discovery config requires publishing an empty retained payload to that **specific** topic. Do not clear the entire `homeassistant/#` namespace or all `fendt/#` topics.
7. Verify no duplicate Fendt entities remain. Remove obsolete manual MQTT helpers/automations on the destination only after confirming the new heartbeat automation and bridge entities work.

**Important:** The old manual topics `fendt/system/online`, `fendt/system/status`, `fendt/router/gps/satellites` and `fendt/system/test` are **not** automatically migrated or cleaned up. Any dashboards/automations that use them must be updated to the new bridge entities or intentionally kept.
