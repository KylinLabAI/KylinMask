// KylinMask — Kotlin SDK build.
//
// Compiles the Java/JNA binding (wrappers/java) together with the Kotlin
// facade so the module is self-contained. Requires libkylinmask at test time:
//   cargo build --release   # repo root
//   ./gradlew test -PkylinmaskLibDir=../../target/release
// (the CI job passes -PkylinmaskLibDir; jna.library.path is set from it).

plugins {
    kotlin("jvm") version "2.0.20"
    application
}

repositories {
    mavenCentral()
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
        ?: "../../target/release"
    systemProperty("jna.library.path", libDir)
    testLogging {
        events("passed", "failed", "skipped")
    }
}
