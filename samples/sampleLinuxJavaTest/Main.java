// sampleLinuxJavaTest — thin entry point for the Linux JVM sample.
//
// The platform-neutral case suite lives in samples/shared/java/SampleMain.java,
// shared with sampleMacJavaTest: JNA resolves the core from -Djna.library.path,
// so only the entry-point name differs between hosts.
public final class Main {

    private Main() {
    }

    public static void main(String[] argv) {
        SampleMain.main(argv);
    }
}
