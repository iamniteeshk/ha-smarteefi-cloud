# Smarteefi Cloud for Home Assistant

A custom integration that controls **Smarteefi** switches, plugs, relays and 4-speed fan regulators through the **Smarteefi Cloud v3 API**. Because it uses the cloud, it works even when the devices are on an isolated IoT Wi-Fi, with no static IPs, no local UDP broadcasts and no firewall changes.

> This uses the same (unofficial) cloud API as the Smarteefi mobile app and signs in with your Smarteefi account email and password.

## Supported devices

| Smarteefi device | Home Assistant entity |
|---|---|
| Switches, plugs, relays, multi-gang switchboards | `switch` |
| Fan controllers / 4-speed regulators (channel name contains "fan" or "regulator") | `fan` with speeds 1–4 (25/50/75/100 %) |
| Curtain controllers | not exposed (skipped) |

Each physical Smarteefi board (serial) becomes one Home Assistant device that groups its channels.

## Installation via Marketplace

1. In Home Assistant, go to **Settings › Marketplace**.
2. Select **Add from link** (top right). If asked, connect your GitHub account once.
3. Enter `https://github.com/iamniteeshk/ha-smarteefi-cloud`, choose **Integration** if asked for the type, and select **Add**.
4. Open **Smarteefi Cloud**, select **Install**, then **restart Home Assistant**.

## Setup

1. Go to **Settings › Devices & services › + Add Integration** and search for **Smarteefi Cloud**.
2. Enter your **Smarteefi email** and **password**, and optionally the **polling interval** (default 30 s, range 15–300 s).
3. Submit. Your switches and fans appear under the integration.

- Change the polling interval later with **Configure** on the integration.
- If the password changes, Home Assistant starts a re-authentication flow where you can enter the new one.

## Notes

- State is polled from the cloud (`/device/cachedstatus`, falling back to `/device/getstatus` per board). Changes made in the Smarteefi app can take up to one polling interval to show.
- The cloud does not reliably report fan speed, so the fan speed shown is the last speed set from Home Assistant.
- Fan detection is based on the channel name. If a fan shows up as a switch (or the other way round), rename the channel in the Smarteefi app, or open an issue.
