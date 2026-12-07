import org.gradle.api.artifacts.dsl.LockMode

// KylinMask — Java SDK build (server integration).
//
// Pure-Java JNA binding over the C-ABI core (wrappers/java/src/main/java). No
// Kotlin, no Android specifics — this is the plain-JVM package for server-side
// integration. The native module is resolved from this package's app-owned
// native/ bundle, staged by scripts/module_contract.py during build/test.
// No module-location environment variable is read; -PkylinmaskLibDir remains
// an optional build-time diagnostic override.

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
    val bundled = file("native")
    val libDir = (project.findProperty("kylinmaskLibDir") as String?)
        ?: if (bundled.isDirectory && bundled.listFiles()?.any { it.name.startsWith("libkylinmask") || it.name == "kylinmask.dll" } == true) {
            bundled.absolutePath
        } else {
            throw GradleException(
                "kylinmask_unavailable: libkylinmask not found under the app bundle at " +
                "${bundled.absolutePath}; run `python3 scripts/build.py build` first.")
        }
    systemProperty("jna.library.path", libDir)
    testLogging {
        events("passed", "failed", "skipped")
    }
}
