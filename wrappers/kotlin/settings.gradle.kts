pluginManagement {
    repositories {
        // Prefer the regional mirror; Maven Central is the fallback.
        maven("https://maven.aliyun.com/repository/gradle-plugin")
        gradlePluginPortal()
        mavenCentral()
    }
}

rootProject.name = "kylinmask-kotlin"
