import { abilityDelegatorRegistry, TestRunner } from '@kit.TestKit';
import { Want } from '@kit.AbilityKit';
import { hilog } from '@kit.PerformanceAnalysisKit';
import { Hypium } from '@ohos/hypium';
import testsuite from '../test/List.test';

const DOMAIN = 0x0000;
const TAG = 'KylinMaskE2E';

/**
 * Entry point selected by `aa test -s unittest OpenHarmonyTestRunner`.
 * Starts the test ability (best effort) and hands the suite to hypium.
 */
export default class OpenHarmonyTestRunner extends TestRunner {
  constructor() {
    super();
  }

  async onPrepare(abilityDelegator: abilityDelegatorRegistry.AbilityDelegator,
                   abilityDelegatorArguments: abilityDelegatorRegistry.AbilityDelegatorArgs): Promise<void> {
    hilog.info(DOMAIN, TAG, 'onPrepare %{public}s', abilityDelegatorArguments.bundleName);
    try {
      const want: Want = {
        bundleName: abilityDelegatorArguments.bundleName,
        abilityName: 'TestAbility'
      };
      abilityDelegator.startAbility(want, (err) => {
        if (err.code) {
          hilog.warn(DOMAIN, TAG, 'startAbility failed: %{public}s', JSON.stringify(err));
        }
      });
    } catch (e) {
      hilog.warn(DOMAIN, TAG, 'startAbility threw: %{public}s', JSON.stringify(e));
    }
    Hypium.hypiumTest(abilityDelegator, abilityDelegatorArguments, testsuite);
  }

  async onRun(): Promise<void> {
    hilog.info(DOMAIN, TAG, 'onRun');
  }
}
