plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.hilt)
    alias(libs.plugins.ksp)
}

android {
    namespace = "com.avstudio.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.avstudio.app"
        minSdk = 29
        targetSdk = 35
        versionCode = 11
        versionName = "1.0.10"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        val cloudUrl = (project.findProperty("AV_CLOUD_URL") as String?)
            ?: System.getenv("AV_CLOUD_URL")
            ?: "https://kumawatvijay901--av-studio-api.us-east.modal.run/"
        val normalizedCloudUrl = if (cloudUrl.endsWith("/")) cloudUrl else "$cloudUrl/"
        buildConfigField("String", "DEFAULT_API_BASE_URL", "\"$normalizedCloudUrl\"")
    }

    flavorDimensions += "variant"
    productFlavors {
        create("standard") {
            dimension = "variant"
            buildConfigField("boolean", "IS_LITE_VARIANT", "false")
            manifestPlaceholders["appName"] = "AV Studio"
        }
        create("lite") {
            dimension = "variant"
            applicationIdSuffix = ".lite"
            versionNameSuffix = "-lite"
            buildConfigField("boolean", "IS_LITE_VARIANT", "true")
            manifestPlaceholders["appName"] = "AV Studio Lite"
            resourceConfigurations += listOf("en", "hi")
        }
    }

    signingConfigs {
        create("release") {
            val ksPath = System.getenv("AV_KEYSTORE_PATH")
            if (!ksPath.isNullOrBlank() && file(ksPath).exists()) {
                storeFile = file(ksPath)
                storePassword = System.getenv("AV_KEYSTORE_PASS")
                keyAlias = System.getenv("AV_KEY_ALIAS")
                keyPassword = System.getenv("AV_KEY_PASS")
            } else {
                // Safe non-committed local debug signing fallback when production release key is absent
                val dbg = signingConfigs.getByName("debug")
                storeFile = dbg.storeFile
                storePassword = dbg.storePassword
                keyAlias = dbg.keyAlias
                keyPassword = dbg.keyPassword
            }
        }
    }

    buildTypes {
        debug {
            if (System.getenv("AV_PREVIEW") == "true") {
                applicationIdSuffix = ".preview"
                versionNameSuffix = "-preview"
            }
            val cloudUrl = (project.findProperty("AV_CLOUD_URL") as String?)
                ?: System.getenv("AV_CLOUD_URL")
            if (!cloudUrl.isNullOrBlank()) {
                val normalized = if (cloudUrl.endsWith("/")) cloudUrl else "$cloudUrl/"
                buildConfigField("String", "DEFAULT_API_BASE_URL", "\"$normalized\"")
            }
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            signingConfig = signingConfigs.getByName("release")
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }
}

dependencies {
    implementation(project(":core"))

    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.navigation.compose)
    implementation(libs.coil.compose)

    // Standard flavor includes on-device Media3 Transformer & Effects for local proxy/trimming
    "standardImplementation"(libs.androidx.media3.transformer)
    "standardImplementation"(libs.androidx.media3.effect)

    implementation(libs.hilt.android)
    ksp(libs.hilt.compiler)
    implementation(libs.androidx.hilt.navigation.compose)
    implementation(libs.androidx.hilt.work)
    ksp(libs.androidx.hilt.compiler)

    implementation(libs.androidx.room.runtime)
    implementation(libs.androidx.room.ktx)
    ksp(libs.androidx.room.compiler)
    implementation(libs.androidx.datastore.preferences)
    implementation(libs.androidx.work.runtime.ktx)

    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    androidTestImplementation(libs.androidx.test.ext)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    debugImplementation(libs.androidx.compose.ui.tooling)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
}
