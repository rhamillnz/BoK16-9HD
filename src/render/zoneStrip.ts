import type * as THREE from 'three/webgpu';

/**
 * Road and path pieces are 4-sided strips: their two short edges cross the road. Returns, per
 * corner, which long edge it lies on (0 or 1), so the shader knows where across the road it is;
 * -1s for anything that is not a quad.
 */
export function stripAcross(loop: readonly THREE.Vector3[]): number[] {
  if (loop.length !== 4) return loop.map(() => -1);
  const len = (a: number, b: number) => loop[a]!.distanceTo(loop[b]!);
  // Edges 0-1 and 2-3 shorter: they cross the road, so corners 0 and 3 share one side.
  return len(0, 1) + len(2, 3) < len(1, 2) + len(3, 0) ? [0, 1, 1, 0] : [0, 0, 1, 1];
}

/**
 * Unit direction (x, z) along a road strip quad, from its long edges (see `stripAcross`); [0, 0] when not a quad.
 */
export function stripDirection(loop: readonly THREE.Vector3[]): [number, number] {
  if (loop.length !== 4) return [0, 0];
  const across = stripAcross(loop);
  // Corners 0 and 1 on the same side: edge 0-1 runs along the road; otherwise edge 1-2 does.
  const [a, b] = across[0] === across[1] ? [loop[0]!, loop[1]!] : [loop[1]!, loop[2]!];
  const dx = b.x - a.x,
    dz = b.z - a.z;
  const len = Math.hypot(dx, dz);
  return len > 1e-6 ? [dx / len, dz / len] : [0, 0];
}
