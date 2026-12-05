//! JNI front-end for the Kotlin `BosunBluetoothBridge` singleton, which owns
//! the RFCOMM link to the Raspberry Pi hub's Bosun service (see
//! `bt_serial.rs` for the session built on it). Calls run on attached Rust
//! worker threads like `android_native.rs`'s, never on Android's UI thread:
//! `open` blocks while the link connects, and `listDevices` while Android
//! asks for the Bluetooth permission.
//!
//! Kotlin contract - keep in sync with `BosunBluetoothBridge.kt`:
//!
//! ```kotlin
//! package com.bosun.app
//!
//! object BosunBluetoothBridge {
//!   @JvmStatic fun listDevices(context: Context): String // JSON array
//!   @JvmStatic fun open(context: Context, address: String, generation: Long): String
//!   @JvmStatic fun close(generation: Long)
//!   @JvmStatic fun read(generation: Long, maxLen: Int, timeoutMs: Int): ByteArray
//!   @JvmStatic fun write(generation: Long, data: ByteArray)
//!   @JvmStatic fun openSettings(context: Context)
//! }
//! ```
//!
//! Every method throws with a user-readable message on failure; `read`
//! returns an empty array when nothing arrived in time and throws once the
//! link has ended.
#![cfg(target_os = "android")]

use jni::objects::{JByteArray, JValue};

use super::android_native::{
    application_context, jstring_to_rust, load_class, take_pending_exception, with_jni,
};

const BRIDGE_CLASS: &str = "com/bosun/app/BosunBluetoothBridge";
const LIST_SIG: &str = "(Landroid/content/Context;)Ljava/lang/String;";
const OPEN_SIG: &str = "(Landroid/content/Context;Ljava/lang/String;J)Ljava/lang/String;";
const CLOSE_SIG: &str = "(J)V";
const READ_SIG: &str = "(JII)[B";
const WRITE_SIG: &str = "(J[B)V";
const SETTINGS_SIG: &str = "(Landroid/content/Context;)V";

/// Paired devices as the bridge's JSON array (`bt_serial::parse_devices`).
pub fn list_devices() -> Result<String, String> {
    with_jni(move |env, activity| {
        let context = application_context(env, activity)?;
        let class = load_class(env, activity, BRIDGE_CLASS)?;
        let value = env
            .call_static_method(class, "listDevices", LIST_SIG, &[JValue::Object(&context)])
            .and_then(|v| v.l());
        take_pending_exception(env)?;
        let value = value.map_err(|e| format!("listDevices: {e}"))?;
        jstring_to_rust(env, &value)
    })
}

/// Connects to the Bosun service of the paired device `address`. Returns
/// the device's display name.
pub fn open(address: String, generation: u64) -> Result<String, String> {
    with_jni(move |env, activity| {
        let context = application_context(env, activity)?;
        let address = env.new_string(&address).map_err(|e| format!("new_string: {e}"))?;
        let class = load_class(env, activity, BRIDGE_CLASS)?;
        let value = env
            .call_static_method(
                class, "open", OPEN_SIG,
                &[JValue::Object(&context), JValue::Object(&address), JValue::Long(generation as i64)],
            )
            .and_then(|v| v.l());
        take_pending_exception(env)?;
        let value = value.map_err(|e| format!("open: {e}"))?;
        jstring_to_rust(env, &value)
    })
}

pub fn close(generation: u64) -> Result<(), String> {
    with_jni(move |env, activity| {
        let class = load_class(env, activity, BRIDGE_CLASS)?;
        let result = env.call_static_method(class, "close", CLOSE_SIG, &[JValue::Long(generation as i64)]);
        take_pending_exception(env)?;
        result.map_err(|e| format!("close: {e}"))?;
        Ok(())
    })
}

/// Up to `max_len` bytes, waiting at most `timeout_ms`; empty on timeout.
pub fn read(generation: u64, max_len: usize, timeout_ms: u64) -> Result<Vec<u8>, String> {
    with_jni(move |env, activity| {
        let class = load_class(env, activity, BRIDGE_CLASS)?;
        let value = env
            .call_static_method(
                class, "read", READ_SIG,
                &[JValue::Long(generation as i64), JValue::Int(max_len as i32), JValue::Int(timeout_ms as i32)],
            )
            .and_then(|v| v.l());
        take_pending_exception(env)?;
        let value = value.map_err(|e| format!("read: {e}"))?;
        let array = JByteArray::from(value);
        env.convert_byte_array(&array).map_err(|e| format!("read decode: {e}"))
    })
}

/// Writes all of `data` (RFCOMM flow control may make this wait).
pub fn write(generation: u64, data: Vec<u8>) -> Result<(), String> {
    with_jni(move |env, activity| {
        let class = load_class(env, activity, BRIDGE_CLASS)?;
        let array = env.byte_array_from_slice(&data).map_err(|e| format!("write encode: {e}"))?;
        let result = env.call_static_method(
            class, "write", WRITE_SIG,
            &[JValue::Long(generation as i64), JValue::Object(&array)],
        );
        take_pending_exception(env)?;
        result.map_err(|e| format!("write: {e}"))?;
        Ok(())
    })
}

/// Opens Android's Bluetooth settings, where the Pi is paired.
pub fn open_settings() -> Result<(), String> {
    with_jni(move |env, activity| {
        let context = application_context(env, activity)?;
        let class = load_class(env, activity, BRIDGE_CLASS)?;
        let result = env.call_static_method(class, "openSettings", SETTINGS_SIG, &[JValue::Object(&context)]);
        take_pending_exception(env)?;
        result.map_err(|e| format!("openSettings: {e}"))?;
        Ok(())
    })
}
