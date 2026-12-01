import org.gradle.api.artifacts.dsl.LockMode

// KylinMask — Java SDK build (server integration).
//
// Pure-Java JNA binding over the C-ABI core (wrappers/java/src/main/java). No
// Kotlin, no Android specifics — this is the plain-JVM package for server-side
// integration. Requires libkylinmask at test time:
//   python3 scripts/build.py build   # -> build/<platform>/release/stage/lib
//   gradle test -PkylinmaskLibDir=../../build/<platform>/release/stage/lib
// (scripts/local.py and scripts/package_bindings.py both pass
// -PkylinmaskLibDir automatically; jna.library.path is set from it).

plugins {
    java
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
    testImplementation("org.junit.jupiter:junit-jupiter:5.10.0")
}

tasks.test {
    useJUnitPlatform()
    val libDir = (project.findProperty("kylinmaskLibDir") as String?)
        ?: System.getenv("KYLINMASK_LIB_DIR")
        // No relative `target/` fallback: build/ is the only artifact root
        // (OutputFolder §9), and the build/<platform>/<config> slug cannot be
        // derived here without duplicating the host matrix. Fail loudly instead.
        ?: throw GradleException(
            "set -PkylinmaskLibDir (e.g. ../../build/<platform>/release/stage/lib) " +
            "or KYLINMASK_LIB_DIR; build the native lib first " +
            "(`python3 scripts/build.py build`).")
    systemProperty("jna.library.path", libDir)
    testLogging {
        events("passed", "failed", "skipped")
    }
}
