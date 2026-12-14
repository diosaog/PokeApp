import { useState, type ReactNode } from "react";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import type { Model } from "../api/types";
import { Card, Empty } from "../ui";
import {
  GenderMark,
  PokemonSprite,
  PokemonStatusFlags,
} from "../pokemon/presentation";
import { pokemonTitle, pokemonName } from "../pokemon/localization";
import { PokemonDetailModal, type DetailPokemon } from "./pokemon-details";

export function collectionLocation(value: string) {
  const team = /^Equipo · (\d+)$/.exec(value);
  const box = /^Caja (\d+) · (\d+)$/.exec(value);
  return team
    ? { box: 0, slot: Number(team[1]) }
    : box
      ? { box: Number(box[1]), slot: Number(box[2]) }
      : null;
}
export function Collection({
  slots,
  showDead = false,
  visibility = "self",
  deadBox = null,
  animateTeam = false,
  partyAction,
  partyCenter,
  boxAction,
}: {
  slots: (Model<"SlotRead"> | Model<"PublicSlotRead">)[];
  visibility?: "self" | "public";
  showDead?: boolean;
  // A trainer's team in Entrenadores moves; «Mi PC» and every box stay still.
  animateTeam?: boolean;
  // The participant's dead box in the season (Box 8 unless the administrator
  // set another); none outside a season.
  deadBox?: number | null;
  // An action about the team shown here (own profile: «Generar Poképaste»).
  partyAction?: ReactNode;
  // Centred above the six, between slots 3 and 4 (own profile: «Fijar Equipo»).
  partyCenter?: ReactNode;
  // What can be done with ONE box, in the corner of its panel while it is open
  // (own profile: «Caja 4»). That box is always listed, even when empty.
  boxAction?: { box: number; action: ReactNode };
}) {
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<DetailPokemon | null>(null);
  const located = slots.map((s) => ({
    ...s,
    position: collectionLocation(s.location),
  }));
  // The API omits empty boxes. Count only boxes with observed content, never
  // invent a total save capacity or infer emptiness of unpublished boxes.
  const observed = new Set(
    located.flatMap((s) => (s.position?.box ? [s.position.box] : [])),
  );
  const boxes = [
    ...new Set([...observed, ...(boxAction ? [boxAction.box] : [])]),
  ].sort((a, b) => a - b);
  // The open box by its number: a sync may add or empty others around it.
  const [open, setOpen] = useState(boxes[0]);
  const current = Math.max(0, boxes.indexOf(open)),
    box = boxes[current];
  const moveBox = (delta: number) => {
    if (boxes.length <= 1) return;
    setOpen(boxes[(current + delta + boxes.length) % boxes.length]);
  };
  const team = located.filter((s) => s.position?.box === 0);
  const inBox = located.filter((s) => s.position?.box === box);
  function slot(
    p: Model<"PrivatePokemonRead"> | Model<"PokemonRead"> | undefined,
    key: number,
    label: string,
    animated = false,
  ) {
    return p ? (
      <button
        className="pc-slot pokemon"
        key={key}
        onClick={() =>
          setSelected(
            visibility === "self" && "ability" in p && "nature" in p
              ? { visibility: "self", pokemon: p }
              : { visibility: "public", pokemon: p },
          )
        }
        aria-label={`${pokemonTitle(p)} · ${label}`}
      >
        <PokemonSprite
          isEgg={p.is_egg}
          species={p.species}
          form={p.form}
          shiny={p.is_shiny}
          animated={animated}
        />
        {!p.is_egg && <PokemonStatusFlags flags={p.status_flags} />}
        <span>{pokemonTitle(p)}</span>
        {!p.is_egg && visibility === "self" && "gender" in p && (
          <GenderMark gender={p.gender} />
        )}
        {p.is_egg ? (
          <small>Sin eclosionar</small>
        ) : (
          <small>Nv. {p.level ?? "—"}</small>
        )}
        {!p.is_egg && !!p.form && <small>Forma {p.form}</small>}
      </button>
    ) : (
      <div
        className="pc-slot vacant"
        key={key}
        aria-label={`${label}: sin Pokémon`}
      >
        <span>·</span>
      </div>
    );
  }
  const found = located.filter((s) =>
    (s.pokemon.is_egg
      ? "Huevo"
      : `${pokemonName("species", s.pokemon.species)} ${s.pokemon.nickname}`
    )
      .toLocaleLowerCase("es")
      .includes(search.toLocaleLowerCase("es")),
  );
  return (
    <div className="collection">
      <Card className="party-panel">
        {partyCenter ? (
          <div className="section-row has-center">
            <div className="party-title">
              <h2>Equipo</h2>
              <span className="caption">{team.length} / 6</span>
            </div>
            <div className="party-center">{partyCenter}</div>
            <div className="party-action">{partyAction}</div>
          </div>
        ) : (
          <div className="section-row">
            <h2>Equipo</h2>
            <span className="caption">{team.length} / 6</span>
            {partyAction}
          </div>
        )}
        <div className="party-slots">
          {Array.from({ length: 6 }, (_, i) =>
            slot(
              team.find((s) => s.position?.slot === i + 1)?.pokemon,
              i,
              `Equipo ${i + 1}`,
              animateTeam,
            ),
          )}
        </div>
      </Card>
      <Card className="box-panel">
        <div className="box-toolbar">
          <div className="box-controls">
            <button
              className="icon-button"
              aria-label="Caja anterior"
              disabled={boxes.length <= 1}
              onClick={() => moveBox(-1)}
            >
              <ChevronLeft />
            </button>
            <div>
              <h2>
                {box ? `Caja ${box}` : "Cajas"}
                {box === deadBox && <small> · Muertos</small>}
              </h2>
              <span className="caption">
                {!boxes.length
                  ? "Sin cajas con Pokémon"
                  : observed.size === boxes.length
                    ? `${current + 1} / ${boxes.length} cajas con Pokémon`
                    : `${current + 1} / ${boxes.length} cajas`}
              </span>
            </div>
            <button
              className="icon-button"
              aria-label="Caja siguiente"
              disabled={boxes.length <= 1}
              onClick={() => moveBox(1)}
            >
              <ChevronRight />
            </button>
          </div>
          <label className="pc-search">
            <Search size={16} />
            <input
              type="search"
              aria-label="Buscar Pokémon"
              placeholder="Buscar especie o apodo"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          {boxAction && box === boxAction.box && boxAction.action}
        </div>
        {search ? (
          <>
            <p className="caption">
              {found.length} coincidencias
              {found.length > 30 ? " · Primeras 30" : ""}
            </p>
            <div className="box-slots">
              {found.slice(0, 30).map((s, i) => slot(s.pokemon, i, s.location))}
            </div>
            {!found.length && <Empty>No hay coincidencias.</Empty>}
          </>
        ) : box ? (
          <div
            className="box-slots"
            aria-label={`Contenido de Caja ${box}`}
            data-wallpaper={box % 6}
          >
            {Array.from({ length: 30 }, (_, i) =>
              slot(
                inBox.find((s) => s.position?.slot === i + 1)?.pokemon,
                i,
                `Caja ${box}, posición ${i + 1}`,
              ),
            )}
          </div>
        ) : (
          <Empty>Todavía no hay Pokémon en las cajas disponibles.</Empty>
        )}
      </Card>
      {showDead && deadBox != null && (
        <Card>
          <h2>Muertos · Caja {deadBox}</h2>
          <div className="dead-slots">
            {located
              .filter((s) => s.position?.box === deadBox)
              .map((s, i) => slot(s.pokemon, i, s.location))}
          </div>
          {!located.some((s) => s.position?.box === deadBox) && (
            <p className="muted">Ninguno.</p>
          )}
        </Card>
      )}
      {selected && (
        <PokemonDetailModal {...selected} onClose={() => setSelected(null)} />
      )}
    </div>
  );
}
