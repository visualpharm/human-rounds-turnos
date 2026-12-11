// service.mjs keeps thin wrappers over its pure logic module, which boot() receives as `L`.
// Tests that evaluate those wrappers' source verbatim (new Function / vm) import this file
// so the free variable `L` resolves to the real module.
import * as ServiceLogic from '../../app/modules/turnos/service-logic.mjs';

globalThis.L = ServiceLogic;
export default ServiceLogic;
