# Smarteefi Cloud for Home Assistant

A custom integration that controls **Smarteefi** switches, plugs, relays and 4-speed fan regulators through the **Smarteefi Cloud v3 API**. Because it uses the cloud, it works even when the devices are on an isolated IoT Wi-Fi, with no static IPs, no local UDP broadcasts and no firewall changes.

This integration talks to the same unofficial cloud API as the Smarteefi mobile app and signs in with your Smarteefi account email and password. It is an independent community project and is not affiliated with Smarteefi.

**Current version: 0.2.0** · Requires Home Assistant **2024.1** or newer.

## Supported devices

| Smarteefi device | Home Assistant entity |
|---|---|
| Switches, plugs, relays, multi-gang switchboards | `switch` |
| Fan controllers / 4-speed regulators (channel name contains "fan" or "regulator") | `fan` with speeds 1–4 (25/50/75/100 %) |
| Curtain controllers | skipped (not exposed) |

Each physical Smarteefi board (serial) becomes one Home Assistant device that groups its channels.

## Installation via Home Assistant Marketplace

1. In Home Assistant, go to **Settings › Marketplace**.
2. Select **Add from link** (top right). If asked, connect your GitHub account once.
3. Enter `https://github.com/iamniteeshk/ha-smarteefi-cloud`, choose **Integration** if asked for the type, and select **Add**.
4. Open **Smarteefi Cloud**, select **Install**, then **restart Home Assistant**.

## Installation via HACS

1. Open **HACS**.
2. Open the three-dot menu and choose **Custom repositories**.
3. Add `https://github.com/iamniteeshk/ha-smarteefi-cloud` with category **Integration**.
4. Search for **Smarteefi Cloud**, install it, then **restart Home Assistant**.

## Manual installation

1. Copy the `custom_components/smarteefi_cloud` folder into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

## Setup

1. Go to **Settings › Devices & services › + Add Integration** and search for **Smarteefi Cloud**.
2. Enter your **Smarteefi email** and **password**, and optionally the **polling interval** (default 30 s, range 10–300 s).
3. Submit. Your switches and fans appear under the integration.

- Change the polling interval later with **Configure** on the integration.
- If the password changes, Home Assistant starts a re-authentication flow where you can enter the new one.

A shorter interval picks up wall-switch toggles sooner. 10 seconds is the minimum; 30 seconds is a good default for most homes.

## How state is updated

Home Assistant polls each board with live `POST /device/getstatus` (`switchmap: 255`), the same approach used by the maintained Homebridge Smarteefi plugins. That live call is what reports manual wall-switch toggles.

`POST /device/cachedstatus` is used only when a live status request fails because of a network error or timeout. On Smarteefi Cloud v3 the cached endpoint can lag behind the device and overwrite a recent Home Assistant toggle with stale state.

If a board reports offline (`major_ecode` 6), its entities become unavailable and the last known state is kept until the board responds again.

## Troubleshooting

**The integration does not appear after install**  
Restart Home Assistant after installing. Confirm `custom_components/smarteefi_cloud/manifest.json` is present.

**Login fails**  
Use the same email and password as the Smarteefi mobile app. If you recently changed the password, complete the re-authentication prompt in Home Assistant.

**A wall switch change takes a few seconds to show**  
State is polled. Wait for the next polling interval, or lower the interval under **Configure** (minimum 10 s).

**A fan shows up as a switch, or a switch as a fan**  
Fan detection uses the channel name. Rename the channel in the Smarteefi app so it contains `fan` or `regulator`, or open an issue.

**Fan speed looks wrong after a change made outside Home Assistant**  
The cloud does not reliably report fan speed, so the speed shown is the last speed set from Home Assistant.

**Entities become unavailable**  
The board may be offline, or the cloud request timed out and no cached fallback was available. Check the device in the Smarteefi app and the Home Assistant logs for `smarteefi_cloud`.

**Enable debug logging**

```yaml
logger:
  default: info
  logs:
    custom_components.smarteefi_cloud: debug
```

Passwords and access tokens are redacted from these logs.

## Requirements

- Home Assistant 2024.1 or newer
- A Smarteefi account with Cloud v3 devices
- Outbound HTTPS to `www.smarteefi.com`

## License

MIT. See [LICENSE](LICENSE).
