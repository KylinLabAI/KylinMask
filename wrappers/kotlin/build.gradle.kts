import org.gradle.api.artifacts.dsl.LockMode

// KylinMask — Kotlin SDK build.
//
// Compiles the Java/JNA binding (wrappers/java) together with the Kotlin
// facade so the module is self-contained. Requires libkylinmask at test time:
//   python3 scripts/build.py build   # -> build/<platform>/release/stage/lib
//   ./gradlew test -PkylinmaskLibDir=../../build/<platform>/release/stage/lib
// (scripts/local.py and scripts/package_bindings.py both pass
// -PkylinmaskLibDir automatically; jna.library.path is set from it).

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
    val libDir = (project.findProperty("kylinmaskLibDir") as String?)
        ?: System.getenv("KYLINMASK_LIB_DIR")
        // No relative `target/` fallback: build/ is the only artifact root
        // (OutputFolder §9), and the build/<platform>/<config> slug cannot be
        // derived here without duplicating the host matrix. Fail loudly instead
        // of silently pointing at a directory that does not exist.
        ?: error(
            "kylinmaskLibDir / KYLINMASK_LIB_DIR is unset — build the core "
                + "first (`python3 scripts/build.py build`); scripts/local.py "
                + "and scripts/package_bindings.py pass -PkylinmaskLibDir "
                + "automatically."
        )
    systemProperty("jna.library.path", libDir)
    testLogging {
        events("passed", "failed", "skipped")
    }
}
