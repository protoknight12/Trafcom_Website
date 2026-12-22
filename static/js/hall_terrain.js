// The mountains around the hall (static/hall3d/terrain.glb, made by blender/build_terrain.py). The mesh is a polar grid around the
// hall - ring i at R0 * 1.04^i metres, one spoke per degree - so the height anywhere is a lookup in H (blocked(), and the same table as
// a texture for the shader, which lights the slopes and lets the mountains throw shadows on each other and on the valley). The shadow on
// the yard, the building and the panels is the scene's ordinary shadow map: the mesh is a caster like everything else.
import * as THREE from 'three';

const R0 = 60, LG = Math.log(1.04), NR = 135, NS = 360;

export function terrain(gltf, CX = 28, CZ = 6) {              // CX, CZ = the middle of the grid (default: the hall's; the office has its own file and centre)
    let mesh = null;
    gltf.scene.traverse(o => { if (o.isMesh) mesh = o; });
    const pos = mesh.geometry.attributes.position, H = new Float32Array(NR * NS).fill(NaN);
    let top = 0;
    for (let i = 0; i < pos.count; i++) {                      // the compression shuffles the vertices: sort the heights back into the grid
        const dx = pos.getX(i) - CX, dz = pos.getZ(i) - CZ, r = Math.round(Math.log(Math.hypot(dx, dz) / R0) / LG);
        H[Math.max(0, Math.min(NR - 1, r)) * NS + (Math.round(Math.atan2(dz, dx) * 180 / Math.PI) + NS) % NS] = pos.getY(i);
        top = Math.max(top, pos.getY(i));
    }
    for (let k = 0; k < 2 * H.length; k++) {                   // near the middle two vertices can round to one spoke: the empty one takes its neighbour's height
        const i = k % H.length, j = i % NS ? i - 1 : i + NS - 1;
        if (Number.isNaN(H[i])) H[i] = H[j];
    }
    const height = (x, z) => {
        const dx = x - CX, dz = z - CZ, f = Math.log(Math.hypot(dx, dz) / R0) / LG;
        if (f <= 0 || f >= NR - 1) return -1e9;                // the yard is flat; outside the mesh nothing throws a shadow
        const a = (Math.atan2(dz, dx) * 180 / Math.PI + NS) % NS, i = Math.floor(f), j = Math.floor(a) % NS, j1 = (j + 1) % NS, u = f - i, v = a - Math.floor(a);
        return (H[i * NS + j] * (1 - v) + H[i * NS + j1] * v) * (1 - u) + (H[(i + 1) * NS + j] * (1 - v) + H[(i + 1) * NS + j1] * v) * u;
    };
    mesh.userData.height = height;
    // does a mountain stand between point p and the sun (v = unit vector towards it)?
    mesh.userData.blocked = (p, v) => {
        const h = Math.max(1e-3, Math.hypot(v.x, v.z));
        for (let t = 100; t < 14000; t *= 1.04) {
            const y = p.y + v.y / h * t;
            if (y > top) return false;
            if (height(p.x + v.x / h * t, p.z + v.z / h * t) > y) return true;
        }
        return false;
    };

    const tH = new THREE.DataTexture(Uint16Array.from(H, h => THREE.DataUtils.toHalfFloat(h)), NS, NR, THREE.RedFormat, THREE.HalfFloatType);
    tH.wrapS = THREE.RepeatWrapping; tH.minFilter = tH.magFilter = THREE.LinearFilter; tH.needsUpdate = true;
    const uSun = { value: new THREE.Vector4(0, 1, 0, 0) };     // xyz = towards the sun, w: 0 = plain daylight without shadows, 1 = the sun of the chosen moment
    mesh.userData.light = v => { if (v) uSun.value.set(v.x, v.y, v.z, 1); else uSun.value.set(0.4, 0.9, 0.2, 0); };
    mesh.userData.light(null);
    mesh.material = new THREE.MeshBasicMaterial({ map: mesh.material.map, shadowSide: THREE.DoubleSide });
    mesh.material.onBeforeCompile = s => {
        Object.assign(s.uniforms, { tH: { value: tH }, uSun });
        s.vertexShader = s.vertexShader.replace('#include <common>', `#include <common>
            varying vec3 vP; varying vec3 vLit; uniform highp sampler2D tH; uniform vec4 uSun;
            float hAt(vec2 p) {
                vec2 q = p - vec2(${CX}.0, ${CZ}.0); float f = log(max(1.0, length(q)) / ${R0}.0) / ${LG.toFixed(8)};
                return f > ${NR - 1}.0 ? -1e6 : texture2D(tH, vec2((degrees(atan(q.y, q.x)) + 0.5) / ${NS}.0, (max(f, 0.0) + 0.5) / ${NR}.0)).r;
            }`).replace('#include <begin_vertex>', `#include <begin_vertex>
            vP = position;
            { float up = step(0.0, uSun.y), warm = min(1.0, uSun.y * 3.0), amb = uSun.w < 0.5 ? 0.75 : mix(0.1, 0.42 + 0.25 * min(1.0, uSun.y * 2.0), up), s = max(0.0, dot(normal, uSun.xyz)) * up;
              if (uSun.w > 0.5 && s > 0.0) {                   // walk towards the sun; the narrowest gap over a ridge gives the half-shadow
                  vec3 d = uSun.xyz / max(1e-3, length(uSun.xz)); float t = 30.0, free = 1.0;
                  for (int i = 0; i < 40; i++) { vec3 p = position + d * t; free = min(free, smoothstep(-0.0046, 0.0046, (p.y + 3.0 - hAt(p.xz)) / t)); t *= 1.17; }
                  s *= free;
              }
              s *= uSun.w < 0.5 ? 0.9 : 1.9;
              vLit = vec3(amb + s, amb * 1.03 + s * (0.8 + 0.2 * warm), amb * 1.08 + s * (0.5 + 0.45 * warm)); }`);
        // the picture has 10 m pixels: a noise of tree-crown size gives the slopes a grain, fading out with the distance
        s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
            varying vec3 vP; varying vec3 vLit;
            float h1(vec2 p) { p = fract(p * vec2(0.1031, 0.1030)); p += dot(p, p.yx + 33.33); return fract((p.x + p.y) * p.x); }
            float vn(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(h1(i), h1(i + vec2(1, 0)), f.x), mix(h1(i + vec2(0, 1)), h1(i + 1.0), f.x), f.y); }`)
            .replace('#include <map_fragment>', `#include <map_fragment>
            { float d = length(vP - cameraPosition), g = vn(vP.xz / 5.0 + vP.y / 7.0) * exp(-d / 1500.0) + vn(vP.xz / 19.0) * exp(-d / 4000.0) + vn(vP.xz / 70.0) * 0.7;
              float m = 0.5 * exp(-d / 1500.0) + 0.5 * exp(-d / 4000.0) + 0.35; diffuseColor.rgb *= vLit * (1.0 + 0.75 * (g - m)); }`);
    };
    mesh.castShadow = true;
    mesh.raycast = () => { };                                  // clicks go to the hall's objects only
    return mesh;
}
