plugins {
    id("com.android.application")
    id("kotlin-android")
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "ai.kylinlab.kylinmask.sampledartandroid"
    compileSdk = 35

    defaultConfig {
        applicationId = "ai.kylinlab.kylinmask.sampledartandroid"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    sourceSets {
        // libkylinmask.so for the device ABI, copied from build/android-arm64/...
        // by `scripts/e2e.py --platform android-arm64` (gitignored).
        getByName("main").jniLibs.srcDirs("src/main/jniLibs")
    }
    packaging {
        // Dart FFI opens libkylinmask.so from the app's native library dir; the
        // legacy layout keeps it on the filesystem for every Android version.
        jniLibs.useLegacyPackaging = true
    }
}

flutter {
    source = "../.."
}
