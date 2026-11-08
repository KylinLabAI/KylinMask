import { common } from '@kit.AbilityKit';
import { CaseResult, E2ECases } from '../cases/E2ECases';

/**
 * Runs the shared case engine once on load and lists every case.
 *
 * The page is a convenience viewer; the authoritative pass/fail source is the
 * hypium suite in src/ohosTest (same engine, one test per case id).
 */
@Entry
@Component
struct Index {
  @State results: CaseResult[] = [];
  @State summary: string = 'running…';

  aboutToAppear(): void {
    this.runCases();
  }

  async runCases(): Promise<void> {
    const ctx = this.getUIContext().getHostContext() as common.UIAbilityContext;
    const cases = new E2ECases(ctx.resourceManager);
    const results: CaseResult[] = await cases.runAll(false);
    let failed = 0;
    let skipped = 0;
    for (const r of results) {
      if (!r.ok) {
        failed++;
      } else if (r.skipped) {
        skipped++;
      }
    }
    this.results = results;
    this.summary = `${results.length - failed - skipped}/${results.length} passed, ` +
      `${skipped} skipped, ${failed} failed`;
  }

  build() {
    Column() {
      Text('KylinMask E2E')
        .fontSize(20)
        .fontWeight(FontWeight.Bold)
        .margin({ top: 12, bottom: 4 })
      Text(this.summary)
        .fontSize(14)
        .margin({ bottom: 8 })
      List() {
        ForEach(this.results, (r: CaseResult) => {
          ListItem() {
            Row() {
              Text(r.id).fontSize(12).width(64)
              Text(r.skipped ? 'skip' : (r.ok ? 'ok' : 'FAIL')).fontSize(12).width(44)
              Text(r.detail).fontSize(12).layoutWeight(1)
            }.width('100%').padding({ left: 8, right: 8 })
          }
        }, (r: CaseResult) => r.id)
      }
      .layoutWeight(1)
      .width('100%')
    }
    .width('100%')
    .height('100%')
  }
}
