/** Decides how loud each music track is. */

const NORMAL = 0.3;
const WHILE_SPEAKING = 0.1;

/** `chosen` is the index of the track that the user hears. Both tracks run all the time. */
export function decideBgmVolumes(state: {
  chosen: number;
  speaking: boolean;
  hidden: boolean;
}): [number, number] {
  if (state.hidden) return [0, 0];
  const volume = state.speaking ? WHILE_SPEAKING : NORMAL;
  return state.chosen === 0 ? [volume, 0] : [0, volume];
}
