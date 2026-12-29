import rules from './tiles.json';

export type Tile = { symbol: string; label: string; image: string };

// Same matching as updateTiles() on the web page: every place whose keyword appears in
// the text adds its tiles, without repeating a symbol.
export function tilesForPlace(place: string): Tile[] {
  const text = place.trim().toLowerCase();
  const found = new Map<string, Tile>();
  for (const rule of rules) {
    if (!rule.keywords.some((keyword) => text.includes(keyword))) continue;
    for (const tile of rule.tiles) if (!found.has(tile.symbol)) found.set(tile.symbol, tile);
  }
  return [...found.values()];
}
