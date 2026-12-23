// React's own, with room after emoji (roomy.js).
import * as react from "react/jsx-runtime";
import { withRoom } from "./roomy";

export const Fragment = react.Fragment;
export const jsx = (type, props, key) => react.jsx(type, withRoom(props), key);
export const jsxs = (type, props, key) => react.jsxs(type, withRoom(props), key);
