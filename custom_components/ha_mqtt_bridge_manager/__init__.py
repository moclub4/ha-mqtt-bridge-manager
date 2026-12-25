import asyncio
import json
import logging
import re

import paho.mqtt.client as mqtt
from homeassistant.core import callback, Event
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.helpers.event import async_track_time_interval
from datetime import timedelta
from datetime import datetime, timezone

from .const import DOMAIN, CONF_HOST, CONF_PORT, CONF_USERNAME, CONF_PASSWORD, CONF_PREFIX, CONF_ENTITIES, CONF_TLS

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry):
    manager = BridgePublisher(hass, entry)
    await manager.start()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = manager
    return True

async def _async_update_listener(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)

async def async_unload_entry(hass, entry):
    manager = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if manager:
        await manager.stop()
    return True

class BridgePublisher:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.settings = {**entry.data, **entry.options}
        self.prefix = self.settings[CONF_PREFIX].strip("/")
        self.selected = set(entry.options.get(CONF_ENTITIES, []))
        self.device_mappings = entry.options.get('device_mappings', {})
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"ha_bridge_{entry.entry_id[:16]}")
        self.client.reconnect_delay_set(min_delay=1, max_delay=60)
        if self.settings.get(CONF_USERNAME):
            self.client.username_pw_set(self.settings[CONF_USERNAME], self.settings.get(CONF_PASSWORD) or None)
        if self.settings.get(CONF_TLS):
            self.client.tls_set()
        self.client.on_connect = self._on_connect
        self.client.on_connect_fail = self._on_connect_fail
        self.client.on_disconnect = self._on_disconnect
        self.unsubscribe = None
        self.unsubscribe_heartbeat = None
        self._connected = False
        self._published_payloads = {}
        self._availability_topic = f"{self.prefix}/bridge/status"
        self.client.will_set(self._availability_topic, "offline", qos=1, retain=True)

    def _topic(self, entity_id):
        return re.sub(r"[^a-zA-Z0-9_-]", "_", entity_id)

    def _discovery_topic(self, entity_id):
        domain = self._mqtt_domain(entity_id)
        return f"homeassistant/{domain}/ha_bridge_{self.entry.entry_id[:8]}/{self._topic(entity_id)}/config"

    def _mqtt_domain(self, entity_id):
        """Represent all HA domains as read-only MQTT sensors when needed."""
        source_domain = entity_id.split(".", 1)[0]
        if source_domain in ("binary_sensor", "input_boolean"):
            return "binary_sensor"
        return "sensor"

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        self._connected = not reason_code.is_failure
        if self._connected:
            _LOGGER.info("MQTT bridge connected to %s:%s, prefix=%s, selected=%s", self.settings[CONF_HOST], self.settings[CONF_PORT], self.prefix, len(self.selected))
            self.client.publish(self._availability_topic, "online", qos=1, retain=True)
            self._send_heartbeat()
            self.hass.loop.call_soon_threadsafe(self._publish_all)
        else:
            _LOGGER.error("MQTT bridge connection rejected: %s", reason_code)

    def _on_connect_fail(self, client, userdata):
        _LOGGER.error("MQTT bridge cannot reach broker %s:%s; retrying", self.settings[CONF_HOST], self.settings[CONF_PORT])

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self._connected = False
        _LOGGER.warning("MQTT bridge disconnected: %s", reason_code)

    async def start(self):
        await self.hass.async_add_executor_job(self._connect)
        self.unsubscribe = self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._state_changed)
        self.unsubscribe_heartbeat = async_track_time_interval(self.hass, self._heartbeat_tick, timedelta(seconds=60))
        self._publish_all()

    def _connect(self):
        self.client.connect_async(self.settings[CONF_HOST], self.settings[CONF_PORT], keepalive=60)
        self.client.loop_start()
        _LOGGER.info("MQTT bridge connection started for %s:%s", self.settings[CONF_HOST], self.settings[CONF_PORT])

    def _send_heartbeat(self):
        if self._connected:
            self.client.publish(f"{self.prefix}/bridge/heartbeat", datetime.now(timezone.utc).isoformat(), qos=1, retain=False)

    @callback
    def _heartbeat_tick(self, now):
        self._send_heartbeat()

    async def stop(self):
        if self.unsubscribe_heartbeat:
            self.unsubscribe_heartbeat()
        if self.unsubscribe:
            self.unsubscribe()
        if self._connected:
            self.client.publish(self._availability_topic, "offline", qos=1, retain=True)
        await self.hass.async_add_executor_job(self._disconnect)

    def _disconnect(self):
        self.client.disconnect()
        self.client.loop_stop()
        self._connected = False

    @callback
    def _state_changed(self, event: Event):
        entity_id = event.data.get("entity_id")
        if entity_id in self.selected:
            self._publish_entity(entity_id)

    @callback
    def _publish_all(self):
        if not self._connected:
            return
        _LOGGER.info("MQTT bridge publishing %d selected entities", len(self.selected))
        for entity_id in self.selected:
            self._publish_entity(entity_id)
        self._remove_stale_discovery()

    def _remove_stale_discovery(self):
        if not self._connected:
            return
        # Retained discovery configs from an earlier run must be removed.
        previous = set(self.hass.data.get(DOMAIN + "_previous", {}).get(self.entry.entry_id, []))
        for entity_id in previous - self.selected:
            self.client.publish(self._discovery_topic(entity_id), "", qos=1, retain=True)
        self.hass.data.setdefault(DOMAIN + "_previous", {})[self.entry.entry_id] = list(self.selected)

    def _device_info(self, entity_id):
        mapping = self.device_mappings.get(entity_id, {})
        identifier = mapping.get("identifier", "").strip()
        if identifier:
            return {"identifiers": [identifier], "name": mapping.get("name") or identifier}
        return {"identifiers": [f"ha_bridge_{self.entry.entry_id}"], "name": "HA MQTT Bridge"}

    def _publish_entity(self, entity_id):
        if not self._connected:
            return
        domain = entity_id.split(".", 1)[0]
        state = self.hass.states.get(entity_id)
        if state is None:
            _LOGGER.warning("MQTT bridge entity not found: %s", entity_id)
            return
        key = self._topic(entity_id)
        state_topic = f"{self.prefix}/bridge/{key}/state"
        attributes_topic = f"{self.prefix}/bridge/{key}/attributes"
        mqtt_domain = self._mqtt_domain(entity_id)
        payload = {
            "name": state.attributes.get("friendly_name", entity_id),
            "unique_id": f"ha_bridge_{self.entry.entry_id}_{key}",
            "state_topic": state_topic,
            "json_attributes_topic": attributes_topic,
            "availability": [{"topic": self._availability_topic, "payload_available": "online", "payload_not_available": "offline"}, {"topic": f"{self.prefix}/bridge/monitored_status", "payload_available": "online", "payload_not_available": "offline"}, {"topic": f"{self.prefix}/bridge/{key}/availability", "payload_available": "online", "payload_not_available": "offline"}],
            "availability_mode": "all",
            "payload_available": "online",
            "payload_not_available": "offline",
            "device": self._device_info(entity_id),
        }
        if mqtt_domain == "binary_sensor":
            payload.update({"payload_on": "on", "payload_off": "off"})
        for attr in ("icon",):
            if attr in state.attributes:
                payload[attr] = state.attributes[attr]
        if domain == "sensor":
            for attr in ("device_class", "state_class", "unit_of_measurement"):
                if attr in state.attributes:
                    payload[attr] = state.attributes[attr]
        elif domain == "binary_sensor" and "device_class" in state.attributes:
            payload["device_class"] = state.attributes["device_class"]
        discovery_payload = json.dumps(payload, sort_keys=True)
        if self._published_payloads.get(key) != discovery_payload:
            self.client.publish(self._discovery_topic(entity_id), discovery_payload, qos=1, retain=True)
            self._published_payloads[key] = discovery_payload
            _LOGGER.info("MQTT bridge discovery published: %s", entity_id)
        available = state.state not in ("unavailable", "unknown")
        self.client.publish(f"{self.prefix}/bridge/{key}/availability", "online" if available else "offline", qos=1, retain=True)
        if available:
            self.client.publish(state_topic, state.state, qos=1, retain=True)
            try:
                attributes = {"source_entity_id": entity_id, "source_domain": domain}
                attributes.update(state.attributes)
                self.client.publish(attributes_topic, json.dumps(attributes, default=str), qos=1, retain=True)
            except (TypeError, ValueError) as err:
                _LOGGER.warning("MQTT bridge attributes could not be encoded for %s: %s", entity_id, err)
