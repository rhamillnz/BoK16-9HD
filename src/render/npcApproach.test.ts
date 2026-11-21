import { describe, expect, it } from 'vitest';
import { NPC_APPROACH_START, NPC_APPROACH_STOP, npcApproach } from './npcFigures';

describe('npcApproach', () => {
  it('ends just in front of the party, along its heading', () => {
    // Heading 0 is north (+y); 64 is west (counter-clockwise).
    expect(npcApproach(0, 2000, 0, 0, 0).to).toEqual({ x: 0, y: NPC_APPROACH_STOP });
    const west = npcApproach(0, 2000, 0, 0, 64).to;
    expect(west.x).toBeCloseTo(-NPC_APPROACH_STOP);
    expect(west.y).toBeCloseTo(0);
  });

  it('starts where a nearby figure stands', () => {
    expect(npcApproach(1500, 2000, 0, 0, 0).from).toEqual({ x: 1500, y: 2000 });
  });

  it('brings a far figure in to the start distance, on the same line', () => {
    const { from, to } = npcApproach(40000, NPC_APPROACH_STOP, 0, 0, 0);
    expect(Math.hypot(from.x - to.x, from.y - to.y)).toBeCloseTo(NPC_APPROACH_START);
    expect(from.y).toBeCloseTo(to.y);
    expect(from.x).toBeGreaterThan(0);
  });
});
