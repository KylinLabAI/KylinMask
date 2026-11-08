pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "sampleAndroidKotlinTest"
include(":app")
// The SDK module itself, consumed exactly like a published dependency.
include(":kylinmask")
project(":kylinmask").projectDir = file("../../wrappers/kotlin/android")
