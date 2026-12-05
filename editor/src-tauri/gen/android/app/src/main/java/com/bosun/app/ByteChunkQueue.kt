package com.bosun.app

import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * Bytes from a blocking stream that one thread reads, for a caller that may
 * only wait a bounded time (BosunBluetoothBridge.read: a BluetoothSocket's
 * InputStream has no read timeout). A chunk larger than the caller's buffer
 * is handed out in parts; the end of the stream is reported only after
 * every byte before it was taken.
 */
class ByteChunkQueue {
    private val chunks = LinkedBlockingQueue<ByteArray>()
    private var head: ByteArray? = null
    private var headOffset = 0
    private var ended = false

    /** Called by the reading thread with each chunk it read. */
    fun offer(bytes: ByteArray) {
        if (bytes.isNotEmpty()) chunks.put(bytes.copyOf())
    }

    /** Called by the reading thread once the stream ended or failed. */
    fun finish() {
        chunks.put(END)
    }

    /**
     * Up to [maxLen] bytes: an empty array when nothing arrived within
     * [timeoutMs], null once the stream has ended and everything before the
     * end was taken.
     */
    @Synchronized
    fun take(maxLen: Int, timeoutMs: Long): ByteArray? {
        require(maxLen > 0) { "maxLen must be positive" }
        val current = head ?: run {
            if (ended) return null
            val next = chunks.poll(timeoutMs.coerceAtLeast(0), TimeUnit.MILLISECONDS)
                ?: return ByteArray(0)
            if (next === END) {
                ended = true
                return null
            }
            next
        }
        val length = minOf(maxLen, current.size - headOffset)
        val part = current.copyOfRange(headOffset, headOffset + length)
        headOffset += length
        if (headOffset >= current.size) {
            head = null
            headOffset = 0
        } else {
            head = current
        }
        return part
    }

    private companion object {
        /** Identity marker: offer() never queues this instance. */
        val END = ByteArray(0)
    }
}
