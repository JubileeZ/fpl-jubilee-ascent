import assert from "node:assert/strict";
import test from "node:test";
import { searchPlayers } from "../dashboard_site/public/player-search.js";

const players = [
  { id: 1, name: "João Pedro", full_name: "João Pedro Junqueira de Jesus", team: "CHE", team_full: "Chelsea" },
  { id: 2, name: "O’Brien", full_name: "Jake O’Brien", team: "EVE", team_full: "Everton" },
  { id: 3, name: "Calvert-Lewin", team: "LEE", team_full: "Leeds United" },
  { id: 4, name: "Sørloth", full_name: "Alexander Sørloth" },
  { id: 5, name: "Félix", team_full: "Joao Town", ownership_pct: 50 },
];
const ids = (query) => searchPlayers(players, query).map((player) => player.id);

test("player search folds spelling variants and prioritizes player names", () => {
  assert.deepEqual(ids("Joao"), [1, 5]);
  assert.deepEqual(ids("  JOAO   PEDRO "), [1]);
  assert.deepEqual(ids("joaopedro"), [1]);
  assert.deepEqual(ids("Junqueira"), [1]);
  assert.deepEqual(ids("OBrien"), [2]);
  assert.deepEqual(ids("calvert lewin"), [3]);
  assert.deepEqual(ids("sorloth"), [4]);
  assert.deepEqual(ids("chelsea"), [1]);
  assert.deepEqual(ids("jao pedro"), []);
});
