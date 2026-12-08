/** Move (or insert) `id` so it lands at position `index` of `ids`, where `index`
 *  is counted in the list as shown before the move (a drop-indicator position). */
export function placeAt(ids: string[], id: string, index: number): string[] {
  const from = ids.indexOf(id);
  const out = ids.filter((x) => x !== id);
  const at = from >= 0 && from < index ? index - 1 : index;
  out.splice(Math.max(0, Math.min(at, out.length)), 0, id);
  return out;
}
