// KylinMask — Android library (AAR) module.
//
// The Kotlin facade and the Java/JNA binding are compiled into one Android
// library so an app consumes it as a normal Gradle dependency:
//
//   dependencies { implementation(project(":kylinmask")) }   // local
//   dependencies { implementation("ai.kylinlab:kylinmask:<v>@aar") }  // published
//
// The core archive must sit under jniLibs (one ABI per published slug):
//
//   python3 scripts/build.py build --platform android-arm64 --allow-cross
//   python3 scripts/package_bindings.py --lang kotlin   # kylinmask-<v>-kotlin-android-arm64.aar
//
// JNA's Android artifact supplies libjnidispatch.so; this module ships only
// libkylinmask.so.
plugins {
    id("com.android.library") version "8.6.1"
    kotlin("android") version "2.0.20"
}

android {
    namespace = "ai.kylinlab.kylinmask"
    compileSdk = 35

    defaultConfig {
        minSdk = 24
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    // Pin the Kotlin target too: without it Kotlin follows the JVM running
    // Gradle (e.g. 21) while Javac stays at 17, and AGP fails the build with
    // "Inconsistent JVM-target compatibility".
    kotlinOptions {
        jvmTarget = "17"
    }
    sourceSets {
        getByName("main") {
            // Same single-source Java binding the JVM module compiles.
            java.srcDirs("../../java/src/main/java", "../src/main/kotlin")
            jniLibs.srcDirs("src/main/jniLibs")
        }
    }
    packaging {
        jniLibs.useLegacyPackaging = false
    }
}

dependencies {
    // `@aar` is required on Android: it carries libjnidispatch.so for the
    // device ABIs, which the plain JVM jar does not.
    api("net.java.dev.jna:jna:5.14.0@aar")
}
