// index.ets — public surface of the ArkTS SDK.
//
// The only exports are the engine class and the two value types it returns;
// everything else is an implementation detail of the NAPI bridge.
export { MaskEngine, MaskStream } from './KylinMask';
export type { EngineStats, RuleStat } from './KylinMask';
