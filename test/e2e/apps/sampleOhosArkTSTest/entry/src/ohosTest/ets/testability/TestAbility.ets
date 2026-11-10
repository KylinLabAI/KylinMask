import { UIAbility } from '@kit.AbilityKit';
import { hilog } from '@kit.PerformanceAnalysisKit';
import { window } from '@kit.ArkUI';

const DOMAIN = 0x0000;
const TAG = 'KylinMaskE2E';

/**
 * Hosts the hypium run. The suite itself never touches the UI; this ability
 * only gives `aa test` a started UIAbility to attach to.
 */
export default class TestAbility extends UIAbility {
  onWindowStageCreate(windowStage: window.WindowStage): void {
    windowStage.loadContent('testability/pages/TestAbilityPage', (err) => {
      if (err.code) {
        hilog.error(DOMAIN, TAG, 'loadContent failed: %{public}s', JSON.stringify(err));
        return;
      }
      hilog.info(DOMAIN, TAG, 'test ability ready');
    });
  }
}
