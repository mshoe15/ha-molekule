# Molekule PECOAir+ and Glow for Home Assistant

Unofficial cloud integration. It uses the private API of the Molekule app, which can change without notice.

| Device | What you get |
| --- | --- |
| PECOAir+ | Fan (off, speeds 1-5, 6 = Deep Clean, `auto` and `silent` presets), PM1, PM2.5, PM10, VOC, CO2, humidity, air quality, air score, viral index, air changes, filter life, cloud connection |
| Glow | Cloud connection only: the API returned no status or sensor data for it |

## Install

1. In the Home Assistant Marketplace (HACS), add `https://github.com/mshoe15/ha-molekule` as a custom repository of type **Integration**, then install **Molekule**. Or copy `custom_components/molekule` into the `custom_components` folder of your configuration by hand.
2. Restart Home Assistant.
3. Settings > Devices & services > Add integration > Molekule, then sign in with your Molekule app login.

## Not verified on a real device yet

- Commands: the endpoints come from integrations for older Molekule models.
- The VOC unit (ppb), for the same reason.

The cloud does not report the fan speed in the auto modes, so it shows as unknown there. The live sensor feed has no temperature. A sensor type without an entity is logged once as a warning.

## Credits

API details come from [molekule-air-api](https://github.com/MatthewGCampbell/molekule-air-api) (MIT) and [homebridge-molekule](https://github.com/csirikak/homebridge-molekule).
