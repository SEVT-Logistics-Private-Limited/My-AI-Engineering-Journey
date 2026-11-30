# three.js (vendored)

[three.js](https://threejs.org) r170 (npm `three@0.170.0`, MIT, see [LICENSE](LICENSE)), served from this
origin so the page keeps its strict Content-Security-Policy (`script-src 'self'`) and needs no CDN.

| File | From the npm package |
|---|---|
| `three.module.min.js` | `build/three.module.min.js` (unchanged) |
| `GLTFLoader.js` | `examples/jsm/loaders/GLTFLoader.js` |
| `BufferGeometryUtils.js` | `examples/jsm/utils/BufferGeometryUtils.js` |
| `RoomEnvironment.js` | `examples/jsm/environments/RoomEnvironment.js` |
| `RoundedBoxGeometry.js` | `examples/jsm/geometries/RoundedBoxGeometry.js` |

The four add-ons are unchanged except their imports: `from 'three'` became `from './three.module.min.js'`
(and GLTFLoader's `../utils/BufferGeometryUtils.js` became `./BufferGeometryUtils.js`), so no import map is
needed. Tarball integrity, as published by the npm registry:
`sha512-FQK+LEpYc0fBD+J8g6oSEyyNzjp+Q7Ks1C568WWaoMRLW+TkNNWmenWeGgJjV105Gd+p/2ql1ZcjYvNiPZBhuQ==`
