import { headingToVector, normalizeHeading } from './partyController';

/**
 * Follow Road (manual p. 16): with it on, walking forward keeps the party on the road, turning with it, and
 * stops at a fork or a T junction so the player can choose a branch. Pure steering over a road mask (BaK world
 * units: x east, y north).
 */

export interface RoadMask {
  get(x: number, y: number): boolean;
}

/** What to do this frame: steer to a heading, or stop (a fork or junction ahead, or the road ends). */
export type FollowStep = { kind: 'steer'; heading: number } | { kind: 'fork' } | { kind: 'end' };

/** Heading units (256 a circle) between the directions probed, and the widest turn looked at either side. */
const PROBE_STEP = 4;
const PROBE_SPAN = 60;
/** How far along each probe the road is sampled, and how far it is looked along. */
const SAMPLE = 100;
const REACH = 2500;
/**
 * A way on must run at least this far. Longer than the diagonal across a road (roads are 800 wide, so about
 * 1130): a shorter run is only the far side of the road the party stands on.
 */
const MIN_RUN = 1300;
/**
 * A branch of a fork must run this far. At a bend the road's outer corner still shows as a short way straight
 * on; it is a dead end, not a branch, and without this every bend stopped the party as a fork.
 */
const BRANCH_RUN = 2400;
/** Width checked either side to count as standing in the middle of the road. */
const CENTRE_HALF_WIDTH = 120;

/** Clear road along `heading` from (x, y), in world units (up to REACH). */
export function roadRun(mask: RoadMask, x: number, y: number, heading: number): number {
  const d = headingToVector(heading);
  let run = 0;
  for (let t = SAMPLE; t <= REACH; t += SAMPLE) {
    if (!mask.get(x + d.x * t, y + d.y * t)) break;
    run = t;
  }
  return run;
}

/** Standing on the road with road on both sides: the only place Follow Road can be switched on. */
export function onRoadCentre(mask: RoadMask, x: number, y: number, heading: number): boolean {
  if (!mask.get(x, y)) return false;
  const side = headingToVector(heading + 64);
  return (
    mask.get(x + side.x * CENTRE_HALF_WIDTH, y + side.y * CENTRE_HALF_WIDTH) &&
    mask.get(x - side.x * CENTRE_HALF_WIDTH, y - side.y * CENTRE_HALF_WIDTH)
  );
}

interface Way {
  /** Middle of the way, as an offset from the heading probed around (heading units). */
  offset: number;
  /** The furthest the road runs along any direction of the way. */
  depth: number;
}

/**
 * The ways on from (x, y) roughly ahead: runs of neighbouring probe directions where the road goes on at least
 * MIN_RUN, each with the middle of its run and how far the road goes along it.
 */
function findWays(mask: RoadMask, x: number, y: number, heading: number): Way[] {
  const ways: Way[] = [];
  let start: number | undefined;
  let depth = 0;
  for (let o = -PROBE_SPAN; o <= PROBE_SPAN + PROBE_STEP; o += PROBE_STEP) {
    const run = o <= PROBE_SPAN ? roadRun(mask, x, y, heading + o) : 0;
    const open = run >= MIN_RUN;
    if (open && start === undefined) {
      start = o;
      depth = 0;
    }
    if (open) depth = Math.max(depth, run);
    if (!open && start !== undefined) {
      ways.push({ offset: (start + o - PROBE_STEP) / 2, depth });
      start = undefined;
    }
  }
  return ways;
}

/**
 * The ways the party can take from (x, y), as offsets from `heading`. Only ways that go on a good distance
 * (BRANCH_RUN) count as the branches of a fork, so the dead end at the outside of a bend is not taken for one.
 */
export function waysOn(mask: RoadMask, x: number, y: number, heading: number): number[] {
  const ways = findWays(mask, x, y, heading);
  const branches = ways.filter((w) => w.depth >= BRANCH_RUN);
  if (branches.length > 0) return branches.map((w) => w.offset);
  // Only short ways (the road turns or ends close ahead): they are one way on, not a choice.
  return ways.length > 0 ? [ways.reduce((a, b) => (Math.abs(b.offset) < Math.abs(a.offset) ? b : a)).offset] : [];
}

/**
 * One step of road following. `committed`: the party has just picked a branch (it turned at a fork), so take
 * the way nearest its heading instead of stopping again.
 */
export function followRoad(mask: RoadMask, x: number, y: number, heading: number, committed = false): FollowStep {
  const ways = waysOn(mask, x, y, heading);
  if (ways.length === 0) return { kind: 'end' };
  if (ways.length > 1 && !committed) return { kind: 'fork' };
  const best = ways.reduce((a, b) => (Math.abs(b) < Math.abs(a) ? b : a));
  return { kind: 'steer', heading: normalizeHeading(heading + best) };
}
