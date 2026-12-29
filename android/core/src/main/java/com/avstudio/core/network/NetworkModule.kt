package com.avstudio.core.network

import com.avstudio.core.model.RefreshRequestDto
import com.avstudio.core.security.TokenStore
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import okhttp3.*
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.io.IOException
import java.util.concurrent.TimeUnit
import javax.inject.Named
import javax.inject.Provider
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
object NetworkModule {

    @Provides
    @Singleton
    fun provideJson(): Json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        encodeDefaults = true
    }

    @Provides
    @Singleton
    fun provideOkHttpClient(
        tokenStore: TokenStore,
        @Named("defaultBaseUrl") defaultBaseUrl: String,
        apiProvider: Provider<AvStudioApi>
    ): OkHttpClient {
        val dynamicBaseUrlInterceptor = Interceptor { chain ->
            val original = chain.request()
            val targetBase = tokenStore.getBackendBaseUrl(defaultBaseUrl).toHttpUrlOrNull()
            if (targetBase != null) {
                val newUrl = original.url.newBuilder()
                    .scheme(targetBase.scheme)
                    .host(targetBase.host)
                    .port(targetBase.port)
                    .build()
                chain.proceed(original.newBuilder().url(newUrl).build())
            } else {
                chain.proceed(original)
            }
        }

        val authInterceptor = Interceptor { chain ->
            val req = chain.request()
            val path = req.url.encodedPath
            if (path.endsWith("/auth/login") || path.endsWith("/auth/register") || path.endsWith("/auth/refresh")) {
                return@Interceptor chain.proceed(req)
            }
            val token = tokenStore.getAccessToken()
            val authed = if (!token.isNullOrBlank()) {
                req.newBuilder().header("Authorization", "Bearer $token").build()
            } else {
                req
            }
            chain.proceed(authed)
        }

        val tokenAuthenticator = Authenticator { _, response ->
            if (response.request.url.encodedPath.endsWith("/auth/refresh")) return@Authenticator null
            if (responseCount(response) >= 2) return@Authenticator null
            val refresh = tokenStore.getRefreshToken() ?: return@Authenticator null
            synchronized(tokenStore) {
                val currentAccess = tokenStore.getAccessToken()
                val reqToken = response.request.header("Authorization")?.removePrefix("Bearer ")
                if (!currentAccess.isNullOrBlank() && currentAccess != reqToken) {
                    return@synchronized response.request.newBuilder()
                        .header("Authorization", "Bearer $currentAccess")
                        .build()
                }
                val refreshed = runBlocking {
                    runCatching { apiProvider.get().refresh(RefreshRequestDto(refresh)) }.getOrNull()
                }
                if (refreshed != null && refreshed.isSuccessful) {
                    val body = refreshed.body() ?: return@synchronized null
                    tokenStore.saveSession(
                        body.accessToken,
                        body.refreshToken,
                        body.userId,
                        body.email,
                        body.displayName
                    )
                    return@synchronized response.request.newBuilder()
                        .header("Authorization", "Bearer ${body.accessToken}")
                        .build()
                } else {
                    tokenStore.clearSession()
                    null
                }
            }
        }

        val coldStartRetryInterceptor = Interceptor { chain ->
            val req = chain.request()
            val path = req.url.encodedPath
            val isIdempotentUploadControl = req.method.equals("POST", ignoreCase = true) && (
                path.endsWith("/media/upload/init") ||
                    path.endsWith("/complete") ||
                    path.endsWith("/edit") ||
                    path.endsWith("/auth/login")
                )
            val retryableGateway = req.method.equals("GET", ignoreCase = true) ||
                req.method.equals("HEAD", ignoreCase = true) ||
                isIdempotentUploadControl
            val retryableIo = req.method.equals("GET", ignoreCase = true) ||
                req.method.equals("HEAD", ignoreCase = true) ||
                path.endsWith("/media/upload/init") ||
                path.endsWith("/auth/login")
            var attempt = 0
            var lastEx: IOException? = null
            var response: Response? = null
            while (attempt < 3) {
                try {
                    response?.close()
                    response = chain.proceed(req)
                    if (!retryableGateway || response.code !in setOf(502, 503, 504)) {
                        return@Interceptor response
                    }
                } catch (ioe: IOException) {
                    lastEx = ioe
                    if (!retryableIo) throw ioe
                }
                attempt++
                if (attempt < 3) {
                    try {
                        Thread.sleep(2000L * attempt)
                    } catch (_: InterruptedException) {
                        break
                    }
                }
            }
            response ?: throw (lastEx ?: IOException("Cloud server wake-up failed after retries"))
        }

        return OkHttpClient.Builder()
            .connectTimeout(65, TimeUnit.SECONDS)
            .readTimeout(300, TimeUnit.SECONDS)
            .writeTimeout(300, TimeUnit.SECONDS)
            .addInterceptor(dynamicBaseUrlInterceptor)
            .addInterceptor(authInterceptor)
            .addInterceptor(coldStartRetryInterceptor)
            .authenticator(tokenAuthenticator)
            .build()
    }

    private fun responseCount(response: Response): Int {
        var count = 1
        var prior = response.priorResponse
        while (prior != null) {
            count++
            prior = prior.priorResponse
        }
        return count
    }

    @Provides
    @Singleton
    fun provideAvStudioApi(
        client: OkHttpClient,
        json: Json,
        @Named("defaultBaseUrl") defaultBaseUrl: String
    ): AvStudioApi {
        return Retrofit.Builder()
            .baseUrl(defaultBaseUrl)
            .client(client)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(AvStudioApi::class.java)
    }
}
