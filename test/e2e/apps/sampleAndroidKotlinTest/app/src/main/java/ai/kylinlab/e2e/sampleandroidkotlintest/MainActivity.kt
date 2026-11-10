package ai.kylinlab.e2e.sampleandroidkotlintest

import android.app.Activity
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/** Manual shell: "Run all cases" writes both payloads to the app's files dir. */
class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val density = resources.displayMetrics.density
        val pad = (16 * density).toInt()

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
        }
        val status = TextView(this).apply {
            text = "Tap \"Run all cases\" to execute the shared E2E case set " +
                "(cases/v1.json) against the published Kotlin binding."
        }
        val run = Button(this).apply { text = "Run all cases" }
        run.setOnClickListener {
            status.text = try {
                E2eRunner.runAndWrite(this)
            } catch (t: Throwable) {
                "ENVIRONMENT FAILURE: $t"
            }
        }
        root.addView(status)
        root.addView(run)
        setContentView(root)
    }
}
