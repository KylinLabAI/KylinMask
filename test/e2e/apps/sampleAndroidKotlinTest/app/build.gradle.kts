plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "ai.kylinlab.e2e.sampleandroidkotlintest"
    compileSdk = 35

    defaultConfig {
        applicationId = "ai.kylinlab.e2e.sampleandroidkotlintest"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    // Pin the Kotlin target: without it Kotlin follows the JVM running Gradle
    // while Javac stays at 17, and AGP fails with "Inconsistent JVM-target".
    kotlinOptions {
        jvmTarget = "17"
    }

    sourceSets {
        getByName("main") {
            // Shared case set referenced directly (single source, no committed
            // copy): cases/v1.json lands in the APK assets as "v1.json".
            assets.srcDir("../../cases")
        }
    }
    packaging {
        jniLibs.useLegacyPackaging = false
    }
}

dependencies {
    // The published Kotlin binding (kotlin slot) — copied from the kyart
    // restore into app/libs/ by the runner cell (gitignored, see README).
    implementation(files("libs/kylinmask.jar"))
    // JNA's Android artifact supplies libjnidispatch.so for arm64-v8a — the
    // binding's documented Android dependency (wrappers/kotlin/android).
    implementation("net.java.dev.jna:jna:5.14.0@aar")

    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:runner:1.6.1")
}
