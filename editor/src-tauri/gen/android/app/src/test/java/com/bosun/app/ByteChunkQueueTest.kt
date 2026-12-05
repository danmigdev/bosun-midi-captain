package com.bosun.app

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.concurrent.thread

class ByteChunkQueueTest {
    @Test
    fun nothingArrivedIsAnEmptyReadAfterTheTimeout() {
        val queue = ByteChunkQueue()
        val started = System.nanoTime()
        assertArrayEquals(ByteArray(0), queue.take(16, 30))
        assertTrue((System.nanoTime() - started) / 1_000_000 >= 25)
    }

    @Test
    fun chunksArriveInOrderAndLargeOnesAreSplit() {
        val queue = ByteChunkQueue()
        queue.offer("hello\n".toByteArray())
        queue.offer("world\n".toByteArray())
        assertEquals("hel", String(queue.take(3, 0)!!))
        assertEquals("lo\n", String(queue.take(16, 0)!!))
        assertEquals("world\n", String(queue.take(16, 0)!!))
        assertArrayEquals(ByteArray(0), queue.take(16, 0))
    }

    @Test
    fun theEndIsReportedOnlyAfterTheLastBytesAndStays() {
        val queue = ByteChunkQueue()
        queue.offer("tail".toByteArray())
        queue.finish()
        assertEquals("ta", String(queue.take(2, 0)!!))
        assertEquals("il", String(queue.take(2, 0)!!))
        assertNull(queue.take(2, 0))
        assertNull(queue.take(2, 1000))
    }

    @Test
    fun emptyChunksAreIgnoredAndOfferedBytesAreCopied() {
        val queue = ByteChunkQueue()
        val buffer = "abc".toByteArray()
        queue.offer(ByteArray(0))
        queue.offer(buffer)
        buffer[0] = 'x'.code.toByte()
        assertEquals("abc", String(queue.take(16, 0)!!))
    }

    @Test
    fun aWaitingTakeWakesForDataFromTheReaderThread() {
        val queue = ByteChunkQueue()
        val reader = thread {
            Thread.sleep(20)
            queue.offer("late".toByteArray())
        }
        assertEquals("late", String(queue.take(16, 2000)!!))
        reader.join()
    }
}
