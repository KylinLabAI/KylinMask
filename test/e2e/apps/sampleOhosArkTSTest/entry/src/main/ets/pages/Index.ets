// Index.ets — ArkUI viewer for the consumer E2E case set (C01–C06).
// The authoritative pass/fail source is the hypium suite in src/ohosTest
// (same E2ECases engine, one test per case id); this page is a convenience
// runner with a "Run all" button.
import { CaseOutcome, E2ECases } from '../cases/E2ECases';

@Entry
@Component
struct Index {
  @State results: CaseOutcome[] = [];
  @State summary: string = 'not run';
  @State running: boolean = false;

  async runAll(): Promise<void> {
    this.running = true;
    const outcomes: CaseOutcome[] = new E2ECases().runAll();
    let failed = 0;
    for (const r of outcomes) {
      if (!r.ok) {
        failed++;
      }
    }
    this.results = outcomes;
    this.summary = failed === 0
      ? `${outcomes.length}/${outcomes.length} passed`
      : `${outcomes.length - failed}/${outcomes.length} passed, ${failed} failed`;
    this.running = false;
  }

  build() {
    Column() {
      Text('KylinMask E2E — P6 ohos-arm64 ArkTS')
        .fontSize(20)
        .fontWeight(FontWeight.Bold)
        .margin({ top: 12, bottom: 8 })
      Button(this.running ? 'Running…' : 'Run all')
        .onClick(() => {
          this.runAll();
        })
        .margin({ bottom: 8 })
      Text(this.summary)
        .fontSize(14)
        .margin({ bottom: 8 })
      List() {
        ForEach(this.results, (r: CaseOutcome) => {
          ListItem() {
            Row() {
              Text(r.caseId).fontSize(12).width(52)
              Text(r.errorCode.toString()).fontSize(12).width(32)
              Text(r.ok ? 'ok' : 'FAIL').fontSize(12).width(44)
              Text(r.detail).fontSize(12).layoutWeight(1)
            }.width('100%').padding({ left: 8, right: 8 })
          }
        }, (r: CaseOutcome) => r.caseId)
      }
      .layoutWeight(1)
      .width('100%')
    }
    .width('100%')
    .height('100%')
  }
}
