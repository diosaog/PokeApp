import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Pokemon } from "./core";

afterEach(cleanup);

it("keeps egg cards neutral and restores normal species cards after hatching", () => {
  const pokemon = {
    species: "Ekans",
    nickname: "Ekans secreto",
    level: 1,
    types: ["Poison"],
    is_shiny: true,
    is_egg: true,
    form: 3,
  };
  const { container, rerender } = render(
    <Pokemon pokemon={pokemon} animated />,
  );
  expect(screen.getByText("Huevo")).toBeVisible();
  expect(screen.getByText("Sin eclosionar")).toBeVisible();
  expect(screen.getByAltText("Huevo")).toHaveAttribute(
    "src",
    "/visuals/v1/pokemon/egg.png",
  );
  expect(container.innerHTML).not.toMatch(
    /Ekans|23\.png|Poison|poison|shiny|Forma|sparkles/,
  );
  rerender(<Pokemon pokemon={{ ...pokemon, is_egg: false, form: 0 }} />);
  expect(screen.getByText("Ekans secreto")).toBeVisible();
  expect(screen.getByAltText("Ekans")).toHaveAttribute(
    "src",
    "/visuals/v1/pokemon/23.png",
  );
  expect(screen.getByText("Veneno")).toBeVisible();
});
