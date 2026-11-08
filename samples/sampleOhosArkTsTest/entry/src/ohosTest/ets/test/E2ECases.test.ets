import { abilityDelegatorRegistry } from '@kit.TestKit';
import { describe, expect, it } from '@ohos/hypium';
import { ALL_IDS, CaseResult, E2ECases } from '../../../main/ets/cases/E2ECases';

/**
 * One hypium test per manifest case, so a failure names the case id.
 *
 * The suite always runs the full set (nightly cases included): the harness
 * decides which results to report, which keeps `aa test` free of extra
 * parameters.
 */
export default function e2eTest(): void {
  describe('KylinMaskE2E', () => {
    const ctx = abilityDelegatorRegistry.getAbilityDelegator().getAppContext();
    const cases = new E2ECases(ctx.resourceManager);

    for (const id of ALL_IDS) {
      it(`case ${id}`, 0, async (): Promise<void> => {
        const r: CaseResult = await cases.run(id, true);
        // The id is carried into the assertion message as well as the test name
        // so a failing line in the `aa test` log is unambiguous.
        const actual = r.ok ? `${r.id} ok` : `${r.id} FAIL ${r.detail}`;
        expect(actual).assertEqual(`${r.id} ok`);
      });
    }
  });
}
