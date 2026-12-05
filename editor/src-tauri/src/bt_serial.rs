//! Hub sessions over Bluetooth on Android: the Raspberry Pi hub's RFCOMM
//! service (tools/rpi-hub/bosun_hub/bluetooth.py), reached through the
//! Kotlin `BosunBluetoothBridge` (serial/android_bluetooth.rs). The link
//! carries the same line protocol as TCP and uses tcp_serial.rs's session
//! plumbing, so send_command, drain_inbox and disconnect work unchanged.
//!
//! The device list parsing and address checks are pure and compiled on
//! every target so their tests run on the host.
#![cfg_attr(not(target_os = "android"), allow(dead_code))]

use serde::{Deserialize, Serialize};

/// A device paired with this phone. `bosun` is true when Android's cached
/// service list includes the Bosun hub service; a Pi paired before its hub
/// offered Bluetooth may still show false until Android refreshes it.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct BtDevice {
    pub address: String,
    pub name: String,
    #[serde(default)]
    pub bosun: bool,
}

/// Bluetooth names are at most 248 bytes; keep the UI bounded either way.
const MAX_NAME_CHARS: usize = 248;

/// `aa:bb:cc:dd:ee:ff` -> `AA:BB:CC:DD:EE:FF`; anything else is refused.
pub(crate) fn normalize_address(input: &str) -> Result<String, String> {
    let address = input.trim().to_ascii_uppercase();
    let valid = address.len() == 17
        && address.split(':').count() == 6
        && address.split(':').all(|part| part.len() == 2 && part.bytes().all(|b| b.is_ascii_hexdigit()));
    if valid { Ok(address) } else { Err("Select a paired Bluetooth device.".into()) }
}

/// The bridge's JSON list, validated: Bosun hubs first, then by name.
pub(crate) fn parse_devices(json: &str) -> Result<Vec<BtDevice>, String> {
    let raw: Vec<BtDevice> = serde_json::from_str(json)
        .map_err(|e| format!("Unreadable Bluetooth device list: {e}"))?;
    let mut devices: Vec<BtDevice> = Vec::with_capacity(raw.len());
    for device in raw {
        let Ok(address) = normalize_address(&device.address) else { continue; };
        if devices.iter().any(|known| known.address == address) { continue; }
        let name: String = device.name.trim().chars()
            .filter(|c| !c.is_control()).take(MAX_NAME_CHARS).collect();
        let name = if name.is_empty() { address.clone() } else { name };
        devices.push(BtDevice { address, name, bosun: device.bosun });
    }
    devices.sort_by(|a, b| b.bosun.cmp(&a.bosun)
        .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase()))
        .then_with(|| a.address.cmp(&b.address)));
    Ok(devices)
}

#[cfg(target_os = "android")]
pub use android::*;

#[cfg(target_os = "android")]
mod android {
    use std::io::{Read, Write};
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::time::Duration;

    use tauri::{AppHandle, Manager};

    use super::{normalize_address, parse_devices, BtDevice};
    use crate::serial::android_bluetooth as bridge;
    use crate::serial::AppState;
    use crate::tcp_serial::{claim_session, start_session, sync_ping};

    /// The reader polls this often, so a stop is noticed promptly.
    const POLL_MS: u64 = 50;
    static BT_GENERATION: AtomicU64 = AtomicU64::new(0);

    /// Read half (and handshake writer) of one Bluetooth link.
    struct BtLink { generation: u64 }

    impl Read for BtLink {
        fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
            match bridge::read(self.generation, buf.len().min(4096), POLL_MS) {
                Ok(bytes) if bytes.is_empty() => Err(std::io::ErrorKind::WouldBlock.into()),
                Ok(bytes) => {
                    let length = bytes.len().min(buf.len());
                    buf[..length].copy_from_slice(&bytes[..length]);
                    Ok(length)
                }
                Err(error) => Err(std::io::Error::new(std::io::ErrorKind::ConnectionAborted, error)),
            }
        }
    }

    impl Write for BtLink {
        fn write(&mut self, data: &[u8]) -> std::io::Result<usize> {
            bridge::write(self.generation, data.to_vec())
                .map_err(|error| std::io::Error::new(std::io::ErrorKind::BrokenPipe, error))?;
            Ok(data.len())
        }
        fn flush(&mut self) -> std::io::Result<()> { Ok(()) }
    }

    /// Write half installed for hub_send. Dropping it (disconnect, or the
    /// reader seeing the link end) closes the link in the bridge.
    struct BtWriter(BtLink);

    impl Write for BtWriter {
        fn write(&mut self, data: &[u8]) -> std::io::Result<usize> { self.0.write(data) }
        fn flush(&mut self) -> std::io::Result<()> { Ok(()) }
    }

    impl Drop for BtWriter {
        fn drop(&mut self) {
            let _ = bridge::close(self.0.generation);
        }
    }

    #[tauri::command]
    pub async fn bt_list_devices() -> Result<Vec<BtDevice>, String> {
        tauri::async_runtime::spawn_blocking(|| parse_devices(&bridge::list_devices()?))
            .await.map_err(|e| format!("Bluetooth task failed: {e}"))?
    }

    #[tauri::command]
    pub async fn bt_open_settings() -> Result<(), String> {
        tauri::async_runtime::spawn_blocking(bridge::open_settings)
            .await.map_err(|e| format!("Bluetooth task failed: {e}"))?
    }

    #[tauri::command]
    pub async fn bt_connect(address: String, app: AppHandle) -> Result<(), String> {
        tauri::async_runtime::spawn_blocking(move || {
            let state_app = app.clone();
            let state = state_app.state::<AppState>();
            connect_blocking(address, state.inner(), app)
        }).await.map_err(|e| format!("Bluetooth connection task failed: {e}"))?
    }

    fn connect_blocking(address: String, state: &AppState, app: AppHandle) -> Result<(), String> {
        let address = normalize_address(&address)?;
        let mut guard = claim_session(state)?;
        let generation = BT_GENERATION.fetch_add(1, Ordering::AcqRel) + 1;
        bridge::open(address.clone(), generation)?;
        let mut link = BtLink { generation };
        if let Err(error) = sync_ping(&mut link, Duration::from_secs(8), "Bluetooth") {
            let _ = bridge::close(generation);
            return Err(error);
        }
        let writer = BtWriter(BtLink { generation });
        start_session(&mut guard, link, Box::new(writer), format!("bt://{address}"), state, app);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn addresses_are_normalized_and_anything_else_refused() {
        assert_eq!(normalize_address(" b8:27:eb:0a:1B:2c ").unwrap(), "B8:27:EB:0A:1B:2C");
        for bad in ["", "B8:27:EB:0A:1B", "B8-27-EB-0A-1B-2C", "B8:27:EB:0A:1B:2G",
            "B8:27:EB:0A:1B:2C:00", "B827EB0A1B2C", "B8:27:EB:0A:1B:2C x", "../../x"]
        {
            assert!(normalize_address(bad).is_err(), "{bad:?}");
        }
    }

    #[test]
    fn device_list_puts_bosun_hubs_first_and_drops_invalid_entries() {
        let json = r#"[
            {"address":"11:22:33:44:55:66","name":"Headphones","bosun":false},
            {"address":"b8:27:eb:00:00:02","name":"stage-pi","bosun":true},
            {"address":"not-an-address","name":"Broken","bosun":true},
            {"address":"B8:27:EB:00:00:01","name":"  bosun\u0007  ","bosun":true},
            {"address":"B8:27:EB:00:00:01","name":"Duplicate","bosun":false},
            {"address":"AA:AA:AA:AA:AA:AA","name":""}
        ]"#;
        let devices = parse_devices(json).unwrap();
        let summary: Vec<(&str, &str, bool)> = devices.iter()
            .map(|d| (d.address.as_str(), d.name.as_str(), d.bosun)).collect();
        assert_eq!(summary, vec![
            ("B8:27:EB:00:00:01", "bosun", true),
            ("B8:27:EB:00:00:02", "stage-pi", true),
            ("AA:AA:AA:AA:AA:AA", "AA:AA:AA:AA:AA:AA", false),
            ("11:22:33:44:55:66", "Headphones", false),
        ]);
    }

    #[test]
    fn long_names_are_bounded_and_garbage_is_an_error() {
        let name = "x".repeat(1000);
        let json = format!(r#"[{{"address":"AA:BB:CC:DD:EE:FF","name":"{name}","bosun":true}}]"#);
        assert_eq!(parse_devices(&json).unwrap()[0].name.chars().count(), MAX_NAME_CHARS);
        assert!(parse_devices("{}").is_err());
        assert!(parse_devices("not json").is_err());
        assert_eq!(parse_devices("[]").unwrap(), vec![]);
    }
}
