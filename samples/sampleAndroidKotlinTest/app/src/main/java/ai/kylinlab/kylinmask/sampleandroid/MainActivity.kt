package ai.kylinlab.kylinmask.sampleandroid

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Minimal Compose shell: run every E2E case and show PASS / FAIL / SKIP. */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                var rows by mutableStateOf<List<CaseResult>>(emptyList())
                var running by mutableStateOf(false)
                Column(Modifier.fillMaxWidth().padding(16.dp)) {
                    Text("core: ${ai.kylinlab.kylinmask.KylinMask.version()}")
                    Button(
                        enabled = !running,
                        onClick = {
                            running = true
                            lifecycleScope.launch {
                                rows = withContext(Dispatchers.IO) {
                                    E2ECases(assets).runAll(nightly = false)
                                }
                                running = false
                            }
                        },
                    ) { Text(if (running) "Running…" else "Run self-test") }
                    LazyColumn {
                        items(rows) { row ->
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp),
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                Text(row.id)
                                Text(
                                    if (row.skipped) "SKIP" else if (row.ok) "PASS" else "FAIL",
                                    color = when {
                                        row.skipped -> Color.Gray
                                        row.ok -> Color(0xFF1B5E20)
                                        else -> Color(0xFFB00020)
                                    },
                                )
                                Text(row.detail, style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    }
                }
            }
        }
    }
}
