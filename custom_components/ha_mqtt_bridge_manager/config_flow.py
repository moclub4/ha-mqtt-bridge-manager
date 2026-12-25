import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from .const import DOMAIN, CONF_HOST, CONF_PORT, CONF_USERNAME, CONF_PASSWORD, CONF_PREFIX, CONF_ENTITIES, CONF_TLS, DEFAULT_PORT, DEFAULT_PREFIX

class BridgeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            await self.async_set_unique_id(f"{user_input[CONF_HOST]}:{user_input[CONF_PORT]}/{user_input[CONF_PREFIX]}")
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=f"{user_input.get('connection_name', '').strip() or user_input[CONF_PREFIX]} → {user_input[CONF_HOST]}", data=user_input)
        schema = vol.Schema({
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            vol.Optional(CONF_USERNAME, default=""): str,
            vol.Optional(CONF_PASSWORD, default=""): str,
            vol.Required(CONF_PREFIX, default=DEFAULT_PREFIX): str,
            vol.Required(CONF_TLS, default=False): bool,
            vol.Optional("connection_name", default=""): str,
        })
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return BridgeOptionsFlow()

class BridgeOptionsFlow(config_entries.OptionsFlow):
    def __init__(self):
        self._settings = {}
        self._entities = []
        self._index = 0
        self._mappings = {}

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            self._settings = user_input
            self._entities = list(user_input.get(CONF_ENTITIES, []))
            self._mappings = dict(self.config_entry.options.get("device_mappings", {}))
            self._mappings = {entity: mapping for entity, mapping in self._mappings.items() if entity in self._entities}
            self._index = 0
            return await self.async_step_device()
        current = {**self.config_entry.data, **self.config_entry.options}
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=current[CONF_HOST]): str,
            vol.Required(CONF_PORT, default=current[CONF_PORT]): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            vol.Optional(CONF_USERNAME, default=current.get(CONF_USERNAME, "")): str,
            vol.Optional(CONF_PASSWORD, default=current.get(CONF_PASSWORD, "")): str,
            vol.Required(CONF_PREFIX, default=current[CONF_PREFIX]): str,
            vol.Required(CONF_TLS, default=current.get(CONF_TLS, False)): bool,
            vol.Required("require_destination_monitor", default=current.get("require_destination_monitor", False)): bool,
            vol.Optional("connection_name", default=current.get("connection_name", "")): str,
            vol.Optional("default_device_name", default=current.get("default_device_name", "HA MQTT Bridge")): str,
            vol.Optional("default_device_identifier", default=current.get("default_device_identifier", f"ha_bridge_{self.config_entry.entry_id}")): str,
            vol.Optional(CONF_ENTITIES, default=current.get(CONF_ENTITIES, [])):
                selector.EntitySelector(selector.EntitySelectorConfig(multiple=True)),
        })
        return self.async_show_form(step_id="init", data_schema=schema)

    async def async_step_device(self, user_input=None):
        """Configure one entity per screen so labels can be translated."""
        if user_input is not None:
            entity_id = self._entities[self._index]
            identifier = user_input.get("device_identifier", "").strip()
            name = user_input.get("device_name", "").strip()
            if identifier:
                self._mappings[entity_id] = {
                    "identifier": identifier,
                    "name": name or identifier,
                }
            else:
                self._mappings.pop(entity_id, None)
            self._index += 1

        if self._index >= len(self._entities):
            return self.async_create_entry(
                title="",
                data={**self._settings, "device_mappings": self._mappings},
            )

        entity_id = self._entities[self._index]
        previous = self._mappings.get(entity_id, {})
        schema = vol.Schema({
            vol.Optional("device_identifier", description={
                "suggested_value": previous.get("identifier", "")
            }): str,
            vol.Optional("device_name", description={
                "suggested_value": previous.get("name", "")
            }): str,
        })
        return self.async_show_form(
            step_id="device",
            data_schema=schema,
            description_placeholders={
                "entity": entity_id,
                "position": str(self._index + 1),
                "total": str(len(self._entities)),
            },
        )
