import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, expect, it } from "vitest";
import { PokemonSelectorModal, type PokemonTarget } from "./pokemon-selector";

beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function () {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close ??= function () {
    this.removeAttribute("open");
  };
});
afterEach(cleanup);

it("does not reveal egg species in action selectors", () => {
  const target: PokemonTarget = {
    pokemon_entity_id: "egg",
    trainer_id: "owner",
    visibility: "own",
    can_shield: false,
    location: "Caja 6 · 1",
    pokemon: {
      species: "Ekans",
      nickname: "Ekans secreto",
      level: 1,
      is_egg: true,
      is_shiny: true,
      item: "",
      types: ["Poison"],
      form: 3,
    },
  };
  const { container } = render(
    <PokemonSelectorModal
      title="Elige un Pokémon"
      targets={[target]}
      onClose={() => {}}
      onConfirm={() => {}}
      confirmLabel="Elegir"
      confirmation={() => "Confirmar"}
    />,
  );
  expect(screen.getByAltText("Huevo")).toHaveAttribute(
    "src",
    "/visuals/v1/pokemon/egg.png",
  );
  expect(screen.getByText("Sin eclosionar")).toBeVisible();
  expect(container.innerHTML).not.toMatch(/Ekans|23\.png|Poison|shiny|Forma/);
});
