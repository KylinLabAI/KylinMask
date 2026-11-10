import e2eTest from './E2ECases.test';
import fixtureConformanceTest from './FixtureConformance.test';

export default function testsuite(): void {
  e2eTest();
  fixtureConformanceTest();
}
