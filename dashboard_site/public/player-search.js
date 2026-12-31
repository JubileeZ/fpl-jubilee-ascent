const letterVariants = { æ: "ae", œ: "oe", ø: "o", ł: "l", đ: "d", ð: "d", þ: "th", ß: "ss", ı: "i" };

function normalize(value) {
  return String(value ?? "").normalize("NFKD").toLowerCase()
    .replace(/\p{M}/gu, "")
    .replace(/[æœøłđðþßı]/g, (letter) => letterVariants[letter])
    .replace(/['’‘ʼ]/g, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

export function searchPlayers(players, input) {
  const query = normalize(input);
  const words = query.split(" ");
  const compact = query.replaceAll(" ", "");
  const matches = (value) => value.includes(query)
    || value.replaceAll(" ", "").includes(compact)
    || words.every((word) => value.split(" ").some((part) => part.startsWith(word)));
  return players.map((player) => {
    if (!query) return { player, rank: 0 };
    const names = [normalize(player.name), normalize(player.full_name)];
    const club = normalize([player.team, player.team_full].join(" "));
    if (names.some((name) => name === query)) return { player, rank: 0 };
    if (names.some(matches)) return { player, rank: 1 };
    if (matches([...names, club].join(" "))) return { player, rank: 2 };
    return { player, rank: Infinity };
  }).filter(({ rank }) => Number.isFinite(rank))
    .sort((a, b) => a.rank - b.rank || (b.player.ownership_pct ?? 0) - (a.player.ownership_pct ?? 0))
    .map(({ player }) => player);
}
