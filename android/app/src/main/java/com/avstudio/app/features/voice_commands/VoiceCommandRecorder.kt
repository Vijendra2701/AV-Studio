package com.avstudio.app.features.voice_commands

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaPlayer
import android.media.MediaRecorder
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import javax.inject.Inject
import javax.inject.Singleton

/**
 * On-demand microphone recorder creating clean 16kHz PCM WAV files for preview
 * and multilingual Whisper transcription (never runs continuous background mic).
 */
@Singleton
class VoiceCommandRecorder @Inject constructor(
    @ApplicationContext private val context: Context
) {
    private var audioRecord: AudioRecord? = null
    @Volatile private var recording = false
    private var captureThread: Thread? = null
    private var pcmBytes: ByteArrayOutputStream? = null
    private var lastWavFile: File? = null
    private var mediaPlayer: MediaPlayer? = null

    @SuppressLint("MissingPermission")
    fun startRecording(): Boolean {
        if (recording) return false
        val sampleRate = 16000
        val minBuf = AudioRecord.getMinBufferSize(
            sampleRate,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        ).coerceAtLeast(4096)

        val recorder = AudioRecord(
            MediaRecorder.AudioSource.MIC,
            sampleRate,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
            minBuf * 2
        )
        if (recorder.state != AudioRecord.STATE_INITIALIZED) {
            recorder.release()
            return false
        }

        val out = ByteArrayOutputStream()
        pcmBytes = out
        audioRecord = recorder
        recording = true
        recorder.startRecording()

        captureThread = Thread {
            val buf = ByteArray(minBuf)
            while (recording) {
                val read = recorder.read(buf, 0, buf.size)
                if (read > 0) {
                    out.write(buf, 0, read)
                }
            }
        }.apply { start() }
        return true
    }

    suspend fun stopRecording(): File? = withContext(Dispatchers.IO) {
        if (!recording) return@withContext lastWavFile
        recording = false
        runCatching { captureThread?.join(1000) }
        runCatching { audioRecord?.stop() }
        runCatching { audioRecord?.release() }
        audioRecord = null

        val pcm = pcmBytes?.toByteArray() ?: return@withContext null
        if (pcm.isEmpty()) return@withContext null

        val wavFile = File(context.cacheDir, "voice_cmd_${System.currentTimeMillis()}.wav")
        writeWavFile(wavFile, pcm, 16000, 1, 16)
        lastWavFile = wavFile
        wavFile
    }

    fun playPreview(file: File, onFinished: () -> Unit = {}) {
        stopPreview()
        runCatching {
            mediaPlayer = MediaPlayer().apply {
                setDataSource(file.absolutePath)
                setOnCompletionListener { onFinished() }
                prepare()
                start()
            }
        }
    }

    fun stopPreview() {
        runCatching {
            mediaPlayer?.stop()
            mediaPlayer?.release()
        }
        mediaPlayer = null
    }

    private fun writeWavFile(outFile: File, pcmData: ByteArray, sampleRate: Int, channels: Int, bitsPerSample: Int) {
        val byteRate = sampleRate * channels * bitsPerSample / 8
        val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
            put("RIFF".toByteArray())
            putInt(36 + pcmData.size)
            put("WAVE".toByteArray())
            put("fmt ".toByteArray())
            putInt(16)
            putShort(1.toShort()) // PCM
            putShort(channels.toShort())
            putInt(sampleRate)
            putInt(byteRate)
            putShort((channels * bitsPerSample / 8).toShort())
            putShort(bitsPerSample.toShort())
            put("data".toByteArray())
            putInt(pcmData.size)
        }.array()

        FileOutputStream(outFile).use { fos ->
            fos.write(header)
            fos.write(pcmData)
        }
    }
}
