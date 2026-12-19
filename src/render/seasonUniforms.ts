import { uniform } from 'three/tsl';

/**
 * Snow lying on the plants (the new look): 0 in green and barren zones, 1 in the snowy zone. zoneScene sets it when
 * a zone is built; the TreeGen tree, bush and ground-plant materials read it (they are shared between zones, so a
 * uniform rather than a per-zone material).
 */
export const snowCover = uniform(0);
