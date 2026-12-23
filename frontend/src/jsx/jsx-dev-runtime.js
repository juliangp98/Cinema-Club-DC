// React's own, with room after emoji (roomy.js); while developing and in tests.
import * as react from "react/jsx-dev-runtime";
import { withRoom } from "./roomy";

export const Fragment = react.Fragment;
export const jsxDEV = (type, props, ...rest) => react.jsxDEV(type, withRoom(props), ...rest);
