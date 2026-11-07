// sampleLinuxKotlinTest — thin entry point for the Linux Kotlin/JVM sample.
//
// The platform-neutral case suite lives in samples/shared/kotlin/SampleMain.kt,
// shared with sampleMacKotlinTest: JNA resolves the core from
// -Djna.library.path, so only the entry-point name differs between hosts.
fun main(argv: Array<String>) {
    sampleMain(argv)
}
