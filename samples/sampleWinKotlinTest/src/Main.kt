// sampleWinKotlinTest — thin entry point for the Windows Kotlin/JVM sample.
//
// The platform-neutral case suite lives in samples/shared/kotlin/SampleMain.kt,
// shared with sampleMacKotlinTest and sampleLinuxKotlinTest: JNA resolves the
// core from -Djna.library.path (kylinmask.dll), so only the entry-point name
// differs between hosts.
fun main(argv: Array<String>) {
    sampleMain(argv)
}
