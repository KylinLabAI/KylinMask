// Ability.test.ets — instrumented hypium suite for the consumer E2E cell P6.
//
// One test per case id (so a failure names the case id in the `aa test` log)
// plus a payload test that runs the whole C01–C06 set once and writes the
// canonical result payload + environment report into the app's files dir:
//   <filesDir>/kylinmask_e2e_results.json   (byte-compared against golden/v1.json)
//   <filesDir>/kylinmask_e2e_report.json    (environment report, never compared)
// The result JSON is also printed between E2E_RESULTS_BEGIN/END markers so a
// log-scraping collector can pick it up.
import { abilityDelegatorRegistry } from '@kit.TestKit';
import { deviceInfo } from '@kit.BasicServicesKit';
import { fileIo as fs } from '@kit.CoreFileKit';
import { hilog } from '@kit.PerformanceAnalysisKit';
import { describe, expect, it } from '@ohos/hypium';
import { CaseOutcome, CASE_IDS, E2ECases } from '../../../main/ets/cases/E2ECases';

const DOMAIN = 0x0000;
const TAG = 'KylinMaskE2E';

export default function abilityTest(): void {
  describe('KylinMaskConsumerE2E', () => {
    const delegator = abilityDelegatorRegistry.getAbilityDelegator();
    const ctx = delegator.getAppContext();

    function writeOutcomes(outcomes: CaseOutcome[]): void {
      const resultsJson = E2ECases.resultsJson(outcomes);
      const reportJson = E2ECases.reportJson(outcomes, deviceInfo.productModel);

      const resultsFile = fs.openSync(ctx.filesDir + '/kylinmask_e2e_results.json',
        fs.OpenMode.READ_WRITE | fs.OpenMode.CREATE | fs.OpenMode.TRUNC);
      fs.writeSync(resultsFile.fd, resultsJson);
      fs.closeSync(resultsFile);

      const reportFile = fs.openSync(ctx.filesDir + '/kylinmask_e2e_report.json',
        fs.OpenMode.READ_WRITE | fs.OpenMode.CREATE | fs.OpenMode.TRUNC);
      fs.writeSync(reportFile.fd, reportJson);
      fs.closeSync(reportFile);

      hilog.info(DOMAIN, TAG, 'E2E_RESULTS_BEGIN %{public}s', resultsJson);
      hilog.info(DOMAIN, TAG, 'E2E_REPORT_BEGIN %{public}s', reportJson);
    }

    it('e2e_payload_written', 0, async (): Promise<void> => {
      const outcomes: CaseOutcome[] = new E2ECases().runAll();
      writeOutcomes(outcomes);
      let failed = 0;
      for (const r of outcomes) {
        if (!r.ok) {
          failed++;
        }
      }
      expect(failed).assertEqual(0);
    });

    for (const id of CASE_IDS) {
      it(`case ${id}`, 0, async (): Promise<void> => {
        const r: CaseOutcome = new E2ECases().run(id);
        // The id is carried into the assertion message as well as the test
        // name so a failing line in the `aa test` log is unambiguous.
        const actual = r.ok ? `${r.caseId} ok` : `${r.caseId} FAIL ${r.detail}`;
        expect(actual).assertEqual(`${r.caseId} ok`);
      });
    }
  });
}
