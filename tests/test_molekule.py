"""Runs the integration in a real Home Assistant core against a fake cloud."""

import re
from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.molekule  # noqa: F401 - load before the test core adds its own

URL = "https://api.molekule.com/users/me/devices"
LOGIN = {"username": "a@b.c", "password": "pw"}


class FakeCognito:
    fail = None
    access_token, id_token = "ACCESS", "ID"

    def __init__(self, *a, **k): ...

    def authenticate(self, password):
        if self.fail:
            err = Exception(self.fail)
            err.response = {"Error": {"Code": self.fail}}
            raise err


@pytest.fixture(autouse=True)
def _cloud(enable_custom_integrations):
    FakeCognito.fail = None
    with patch("pycognito.Cognito", FakeCognito):
        yield


def payload(online="true", **extra):
    """Same shape and types as the real responses from 2026-12-29."""
    return {"content": [
        {"serialNumber": "G1", "name": "Glow", "model": "Glow Humidifier",
         "subProduct": {"product": {"name": "AH"}}, "firmwareVersion": "", "pecoFilter": "",
         "fanspeed": "", "mode": "", "online": "false", "aqi": "", "silent": "",
         "viralIndex": {"status": "NOT_SUPPORTED"}, "airChanges": {"status": "NOT_SUPPORTED"}},
        {"serialNumber": "P1", "name": "PECO Air+", "model": "PECOAir+",
         "subProduct": {"product": {"name": "CD"}}, "firmwareVersion": "11.0.1.9",
         "pecoFilter": "100", "fanspeed": "0", "mode": "off", "online": online,
         "aqi": "Very Bad", "silent": "0", "airScore": 42,
         "viralIndex": {"status": "STALE", "rvi": 75}, "airChanges": {"eAch": 1.878}, **extra},
    ]}


SENSORDATA = {"sensorData": [
    {"type": "PM2_5", "sensorDataValue": [{"v": 9}, {"v": 12}, {"v": -1}]},
    {"type": "CO2", "sensorDataValue": [{"v": 550}]},
    {"type": "PM1", "sensorDataValue": [{"v": 33}]},
    {"type": "AIR_SCORE", "sensorDataValue": [{"v": 30}]},
    {"type": "AGG_RH", "sensorDataValue": [{"v": 0.08}]},
    {"type": "MYSTERY", "sensorDataValue": [{"v": 26.9}]},
]}


async def start(hass, mock, body):
    mock.get(re.compile(r".*/sensordata.*"), json=SENSORDATA)
    mock.get(URL, json=body)
    entry = MockConfigEntry(domain="molekule", data=LOGIN, unique_id="a@b.c")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def value(hass, entity):
    state = hass.states.get(entity)
    assert state, f"{entity} missing; have {sorted(hass.states.async_entity_ids())}"
    return state.state


async def test_online(hass, aioclient_mock, caplog):
    entry = await start(hass, aioclient_mock, payload())
    assert value(hass, "fan.peco_air") == "off"
    assert float(value(hass, "sensor.peco_air_pm2_5")) == 12
    assert float(value(hass, "sensor.peco_air_carbon_dioxide")) == 550
    assert value(hass, "sensor.peco_air_humidity") == "unknown"
    assert value(hass, "sensor.peco_air_air_quality") == "very_bad"
    assert float(value(hass, "sensor.peco_air_air_score")) == 42
    assert value(hass, "sensor.peco_air_viral_index") == "unknown"  # stale
    assert float(value(hass, "sensor.peco_air_filter_life")) == 100
    assert float(value(hass, "sensor.peco_air_pm1")) == 33
    assert "without an entity yet: MYSTERY = 26.9" in caplog.text
    assert caplog.text.count("without an entity yet") == 1  # no chart summaries
    glow = [e for e in hass.states.async_entity_ids() if "glow" in e]
    assert glow == ["binary_sensor.glow_connectivity"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_offline_like_the_real_probe(hass, aioclient_mock):
    await start(hass, aioclient_mock, payload(online="false"))
    assert value(hass, "fan.peco_air") == "unavailable"
    assert value(hass, "sensor.peco_air_pm2_5") == "unavailable"
    assert value(hass, "binary_sensor.peco_air_connectivity") == "off"
    assert float(value(hass, "sensor.peco_air_filter_life")) == 100


@pytest.mark.parametrize(("service", "data", "sent", "state"), [
    ("turn_on", {}, [("set-power-status", {"status": "on"})], "on"),
    ("turn_off", {}, [("set-power-status", {"status": "off"})], "off"),
    ("set_percentage", {"percentage": 50},
     [("set-power-status", {"status": "on"}), ("set-fan-speed", {"fanSpeed": 3})], "on"),
    ("set_percentage", {"percentage": 100},
     [("set-power-status", {"status": "on"}), ("set-fan-speed", {"fanSpeed": 6})], "on"),
    ("set_preset_mode", {"preset_mode": "silent"},
     [("set-power-status", {"status": "on"}), ("enable-smart-mode", {"silent": "1"})], "on"),
])
async def test_commands(hass, aioclient_mock, service, data, sent, state):
    await start(hass, aioclient_mock, payload())
    aioclient_mock.post(re.compile(r".*/P1/actions/.*"), status=204)
    await hass.services.async_call(
        "fan", service, {"entity_id": "fan.peco_air", **data}, blocking=True)
    posts = [(str(u).rsplit("/", 1)[1], b) for m, u, b, _ in aioclient_mock.mock_calls
             if m.upper() == "POST"]
    assert posts == sent
    assert value(hass, "fan.peco_air") == state


async def test_failed_command_keeps_state(hass, aioclient_mock):
    await start(hass, aioclient_mock, payload())
    aioclient_mock.post(re.compile(r".*/actions/.*"), status=404)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "fan", "turn_on", {"entity_id": "fan.peco_air"}, blocking=True)
    assert value(hass, "fan.peco_air") == "off"


@pytest.mark.parametrize(("fail", "result"), [
    (None, "create_entry"), ("NotAuthorizedException", "invalid_auth"),
    ("TooManyRequestsException", "cannot_connect")])
async def test_sign_in_form(hass, aioclient_mock, fail, result):
    FakeCognito.fail = fail
    aioclient_mock.get(re.compile(r".*/sensordata.*"), json=SENSORDATA)
    aioclient_mock.get(URL, json=payload())
    flow = await hass.config_entries.flow.async_init("molekule", context={"source": "user"})
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], LOGIN)
    await hass.async_block_till_done()
    assert (done["errors"]["base"] if fail else done["type"]) == result


async def test_rejected_password_asks_again(hass, aioclient_mock):
    FakeCognito.fail = "NotAuthorizedException"
    await start(hass, aioclient_mock, payload())
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]


@pytest.mark.parametrize(("mode", "speed", "percentage"), [
    ("smart", "0", None),  # real PECOAir+ in silent auto with its fan running
    ("manual", "3", 50),
    ("off", "0", 0),
])
async def test_reported_speed(hass, aioclient_mock, mode, speed, percentage):
    await start(hass, aioclient_mock, payload(mode=mode, fanspeed=speed, silent="1"))
    attributes = hass.states.get("fan.peco_air").attributes
    assert attributes["percentage"] == percentage
    assert attributes["preset_mode"] == ("silent" if mode == "smart" else None)
