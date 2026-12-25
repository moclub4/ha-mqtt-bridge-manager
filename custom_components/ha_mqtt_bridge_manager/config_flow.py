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
            return self.async_create_entry(title=f"MQTT Bridge → {user_input[CONF_HOST]}", data=user_input)
        schema = vol.Schema({
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            vol.Optional(CONF_USERNAME, default=""): str,
            vol.Optional(CONF_PASSWORD, default=""): str,
            vol.Required(CONF_PREFIX, default=DEFAULT_PREFIX): str,
            vol.Required(CONF_TLS, default=False): bool,
        })
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return BridgeOptionsFlow()

class BridgeOptionsFlow(config_entries.OptionsFlow):
    def __init__(self):
        self._settings = {}

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            self._settings = user_input
            return await self.async_step_devices()
        current = {**self.config_entry.data, **self.config_entry.options}
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=current[CONF_HOST]): str,
            vol.Required(CONF_PORT, default=current[CONF_PORT]): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            vol.Optional(CONF_USERNAME, default=current.get(CONF_USERNAME, "")): str,
            vol.Optional(CONF_PASSWORD, default=current.get(CONF_PASSWORD, "")): str,
            vol.Required(CONF_PREFIX, default=current[CONF_PREFIX]): str,
            vol.Required(CONF_TLS, default=current.get(CONF_TLS, False)): bool,
            vol.Optional(CONF_ENTITIES, default=current.get(CONF_ENTITIES, [])): selector.EntitySelector(selector.EntitySelectorConfig(multiple=True)),
        })
        return self.async_show_form(step_id="init", data_schema=schema)

    async def async_step_devices(self, user_input=None):
        """Assign each selected entity to a target MQTT device.

        Use an existing MQTT Discovery identifier (e.g. fendt_515_sge)
        to join an existing MQTT device, or choose a new identifier.
        """
        entities = self._settings.get(CONF_ENTITIES, [])
        current = self.config_entry.options.get("device_mappings", {})
        if user_input is not None:
            mappings = {}
            for index, entity_id in enumerate(entities):
                identifier = user_input.get(f"device_id__{entity_id}", "").strip()
                name = user_input.get(f"device_name__{entity_id}", "").strip()
                if identifier:
                    mappings[entity_id] = {"identifier": identifier, "name": name or identifier}
            return self.async_create_entry(title="", data={**self._settings, "device_mappings": mappings})
        fields = {}
        for index, entity_id in enumerate(entities):
            previous = current.get(entity_id, {})
            fields[vol.Optional(f"device_id__{entity_id}", description={"suggested_value": previous.get("identifier", "")})] = str
            fields[vol.Optional(f"device_name__{entity_id}", description={"suggested_value": previous.get("name", "")})] = str
        return self.async_show_form(step_id="devices", data_schema=vol.Schema(fields),
                                    description_placeholders={"entities": ", ".join(entities)})
