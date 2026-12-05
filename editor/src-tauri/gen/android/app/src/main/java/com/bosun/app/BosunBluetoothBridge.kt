package com.bosun.app

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothSocket
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import android.util.Log
import androidx.core.content.ContextCompat
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.lang.ref.WeakReference
import java.util.UUID
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit

/**
 * JNI-facing singleton owning the Bluetooth link to the Raspberry Pi hub:
 * an RFCOMM connection to the hub's Bosun service, carrying the same line
 * protocol as the hub's TCP port (tools/rpi-hub/bosun_hub/bluetooth.py).
 * The phone pairs with the Pi in Android's Bluetooth settings; this bridge
 * lists the paired devices and connects to the one the user chose.
 *
 * Lifecycle is driven from Rust through JNI (serial/android_bluetooth.rs,
 * bt_serial.rs), on worker threads that may block:
 *
 * ```kotlin
 * object BosunBluetoothBridge {
 *   @JvmStatic fun listDevices(context: Context): String // JSON array
 *   @JvmStatic fun open(context: Context, address: String, generation: Long): String
 *   @JvmStatic fun close(generation: Long)
 *   @JvmStatic fun read(generation: Long, maxLen: Int, timeoutMs: Int): ByteArray
 *   @JvmStatic fun write(generation: Long, data: ByteArray)
 *   @JvmStatic fun openSettings(context: Context)
 * }
 * ```
 *
 * Failures throw with a message the app shows as it is.
 */
object BosunBluetoothBridge {
    private const val TAG = "BosunBluetoothBridge"

    /** The hub's RFCOMM service; keep in sync with SERVICE_UUID in
     * tools/rpi-hub/bosun_hub/bluetooth.py. */
    val SERVICE_UUID: UUID = UUID.fromString("6a1d3b52-8f0e-4c57-9b3e-2f6d7c1a9e04")

    private const val PERMISSION_TIMEOUT_S = 120L
    private const val NO_BLUETOOTH = "This device has no Bluetooth."
    private const val BLUETOOTH_OFF = "Turn on Bluetooth, then try again."
    private const val PERMISSION_NEEDED =
        "Allow Bosun to use Nearby devices, then try again. If Android no longer asks, " +
            "allow it in Android Settings, Apps, Bosun, Permissions."
    private const val NOT_PAIRED = "Pair the Raspberry Pi in Android's Bluetooth settings first."
    private const val LINK_CLOSED = "The Bluetooth connection to the Raspberry Pi ended."

    @Volatile private var activity: WeakReference<MainActivity>? = null
    private val permissionLock = Any()
    private var permissionRequest: CompletableFuture<Boolean>? = null

    private val linkLock = Any()
    @Volatile private var link: Link? = null
    private val generations = SessionGenerationFence()

    private class Link(private val socket: BluetoothSocket) {
        val incoming = ByteChunkQueue()
        private val output = socket.outputStream
        private val reader = Thread({
            val input = socket.inputStream
            val buffer = ByteArray(4096)
            try {
                while (true) {
                    val length = input.read(buffer)
                    if (length < 0) break
                    incoming.offer(buffer.copyOf(length))
                }
            } catch (_: IOException) {
                // Closed by close() or by the Pi: both end the stream.
            } finally {
                incoming.finish()
            }
        }, "bosun-bluetooth-reader").apply { isDaemon = true }

        fun start() = reader.start()

        fun write(data: ByteArray) {
            synchronized(output) {
                output.write(data)
                output.flush()
            }
        }

        fun close() {
            runCatching { socket.close() }
        }
    }

    // ---- MainActivity hooks: the permission prompt needs the activity ----

    fun attach(owner: MainActivity) {
        activity = WeakReference(owner)
    }

    fun detach(owner: MainActivity) {
        if (activity?.get() === owner) {
            activity = null
            onPermissionResult(false)
        }
    }

    fun onPermissionResult(granted: Boolean) {
        val request = synchronized(permissionLock) {
            permissionRequest.also { permissionRequest = null }
        }
        request?.complete(granted)
    }

    // ---- JNI API ----

    @JvmStatic
    @SuppressLint("MissingPermission") // ensurePermission() checks it
    fun listDevices(context: Context): String {
        val adapter = adapter(context)
        ensurePermission(context)
        if (!adapter.isEnabled) throw IllegalStateException(BLUETOOTH_OFF)
        val devices = JSONArray()
        for (device in adapter.bondedDevices.orEmpty()) {
            devices.put(
                JSONObject()
                    .put("address", device.address)
                    .put("name", displayName(device))
                    .put("bosun", device.uuids?.any { it.uuid == SERVICE_UUID } == true),
            )
        }
        return devices.toString()
    }

    /** Connects to the Bosun service of the paired device [address] and
     * returns its display name. Closes any earlier link first. */
    @JvmStatic
    @SuppressLint("MissingPermission")
    fun open(context: Context, address: String, generation: Long): String {
        require(generation > 0) { "invalid session generation" }
        if (!generations.begin(generation)) throw IllegalStateException("stale session")
        synchronized(linkLock) { closeCurrent() }
        val adapter = adapter(context)
        ensurePermission(context)
        if (!adapter.isEnabled) throw IllegalStateException(BLUETOOTH_OFF)
        if (!BluetoothAdapter.checkBluetoothAddress(address)) throw IllegalStateException(NOT_PAIRED)
        val device = adapter.getRemoteDevice(address)
        if (device.bondState != BluetoothDevice.BOND_BONDED) throw IllegalStateException(NOT_PAIRED)
        val name = displayName(device)

        // Blocks until connected or refused, typically a few seconds at most.
        val socket = device.createRfcommSocketToServiceRecord(SERVICE_UUID)
        try {
            socket.connect()
        } catch (e: IOException) {
            runCatching { socket.close() }
            Log.w(TAG, "connect to $address failed", e)
            throw IllegalStateException(
                "Cannot reach $name over Bluetooth. Check that the Raspberry Pi is on and nearby, " +
                    "and that its Bosun installation is up to date.",
            )
        }
        val opened = Link(socket)
        synchronized(linkLock) {
            if (!generations.activate(generation)) {
                opened.close()
                throw IllegalStateException("session superseded while connecting")
            }
            link = opened
            opened.start()
        }
        Log.i(TAG, "connected to $address")
        return name
    }

    @JvmStatic
    fun close(generation: Long) {
        synchronized(linkLock) {
            if (!generations.release(generation)) return
            closeCurrent()
        }
    }

    /** Up to [maxLen] bytes, waiting at most [timeoutMs]: empty when nothing
     * arrived, an exception once the link has ended. */
    @JvmStatic
    fun read(generation: Long, maxLen: Int, timeoutMs: Int): ByteArray {
        val current = link?.takeIf { generations.owns(generation) }
            ?: throw IllegalStateException(LINK_CLOSED)
        val bytes = current.incoming.take(maxLen, timeoutMs.toLong())
            ?: throw IllegalStateException(LINK_CLOSED)
        if (!generations.owns(generation) || link !== current) {
            throw IllegalStateException("stale session completed after reconnect")
        }
        return bytes
    }

    @JvmStatic
    fun write(generation: Long, data: ByteArray) {
        val current = link?.takeIf { generations.owns(generation) }
            ?: throw IllegalStateException(LINK_CLOSED)
        try {
            current.write(data)
        } catch (e: IOException) {
            throw IllegalStateException(LINK_CLOSED, e)
        }
    }

    @JvmStatic
    fun openSettings(context: Context) {
        val intent = Intent(Settings.ACTION_BLUETOOTH_SETTINGS)
        val owner = activity?.get()
        if (owner != null) {
            owner.runOnUiThread { owner.startActivity(intent) }
        } else {
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }

    // ---- helpers ----

    private fun closeCurrent() {
        link?.close()
        link = null
    }

    private fun adapter(context: Context): BluetoothAdapter =
        (context.applicationContext.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager)
            ?.adapter ?: throw IllegalStateException(NO_BLUETOOTH)

    @SuppressLint("MissingPermission")
    private fun displayName(device: BluetoothDevice): String {
        val alias = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) device.alias else null
        return alias?.takeIf { it.isNotBlank() } ?: device.name?.takeIf { it.isNotBlank() } ?: device.address
    }

    private fun hasPermission(context: Context): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.S ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.BLUETOOTH_CONNECT) ==
            PackageManager.PERMISSION_GRANTED

    /** Android 12+ asks for Nearby devices at first use. Waits (on this
     * worker thread) for the user's answer, so the list appears right after
     * "Allow". */
    private fun ensurePermission(context: Context) {
        if (hasPermission(context)) return
        val owner = activity?.get() ?: throw IllegalStateException(PERMISSION_NEEDED)
        val request = synchronized(permissionLock) {
            permissionRequest ?: CompletableFuture<Boolean>().also { created ->
                permissionRequest = created
                owner.runOnUiThread {
                    if (!owner.requestBluetoothPermission()) onPermissionResult(false)
                }
            }
        }
        val granted = try {
            request.get(PERMISSION_TIMEOUT_S, TimeUnit.SECONDS)
        } catch (_: Exception) {
            synchronized(permissionLock) {
                if (permissionRequest === request) permissionRequest = null
            }
            false
        }
        if (!granted || !hasPermission(context)) throw IllegalStateException(PERMISSION_NEEDED)
    }
}
