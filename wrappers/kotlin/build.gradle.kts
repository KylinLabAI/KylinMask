import org.gradle.api.artifacts.dsl.LockMode

// KylinMask — Kotlin SDK build.
//
// Compiles the Java/JNA binding (wrappers/java) together with the Kotlin
// facade so the module is self-contained. The native module is resolved from
// this package's app-owned native/ bundle, staged by scripts/module_contract.py
// during build/test. No module-location environment variable is read;
// -PkylinmaskLibDir remains an optional build-time diagnostic override.

plugins {
    kotlin("jvm") version "2.0.20"
    application
}

repositories {
    // Prefer the regional mirror; Maven Central is the fallback.
    maven("https://maven.aliyun.com/repository/public")
    mavenCentral()
}

dependencyLocking {
    lockAllConfigurations()
    lockMode.set(LockMode.STRICT)
}

dependencies {
    implementation("net.java.dev.jna:jna:5.14.0")
    testImplementation(kotlin("test"))
    testImplementation("com.google.code.gson:gson:2.10.1")
}

// The Java SDK lives one directory up; compile it into this module.
sourceSets {
    main {
        java.srcDir("../java/src/main/java")
    }
}

kotlin {
    jvmToolchain(17)
}

tasks.test {
    useJUnitPlatform()
    val bundled = file("native")
    val libDir = (project.findProperty("kylinmaskLibDir") as String?)
        ?: if (bundled.isDirectory && bundled.listFiles()?.any { it.name.startsWith("libkylinmask") || it.name == "kylinmask.dll" } == true) {
            bundled.absolutePath
        } else {
            error(
                "kylinmask_unavailable: libkylinmask not found under the app bundle at " +
                "${bundled.absolutePath}; run `python3 scripts/build.py build` first."
            )
        }
    systemProperty("jna.library.path", libDir)
    testLogging {
        events("passed", "failed", "skipped")
    }
}
