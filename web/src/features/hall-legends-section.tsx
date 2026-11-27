import type { CSSProperties } from "react";
import { Crown, Trophy } from "lucide-react";
import { pokemonName } from "../pokemon/localization";
import {
  PokemonSprite,
  SpriteGeneration,
  TrainerPhoto,
} from "../pokemon/presentation";
import {
  doublesLegends,
  legendSprite,
  legends,
  type LegendPokemon,
} from "./hall-legends";

const titles = (n: number) => (n === 1 ? "1 título" : `${n} títulos`);

function LegendTeam({
  trainer,
  team,
}: {
  trainer: string;
  team: LegendPokemon[];
}) {
  return (
    <ul className="legend-team" aria-label={`Equipo campeón de ${trainer}`}>
      {team.map(legendSprite).map((pokemon, i) => (
        <li
          key={`${pokemon.species}-${i}`}
          title={pokemon.label ?? pokemonName("species", pokemon.species)}
          style={{ "--i": i } as CSSProperties}
        >
          <PokemonSprite
            species={pokemon.species}
            form={pokemon.form}
            animated
            large
          />
        </li>
      ))}
    </ul>
  );
}

/**
 * Hall de la Fama › Leyendas: the champions of the competitions played before
 * PokeApp. One showcase per trainer, ranked by titles: the portrait on its
 * pedestal, then each title in the colours of its game with the team that
 * won it, only as moving sprites (no moves, items or stats). Static content:
 * see hall-legends.ts. Sprites use the battle models (Gen7 art) so every
 * team, Gen7 Pokémon and alternate forms included, moves in one style.
 */
export function HallLegends() {
  const ranked = [...legends].sort((a, b) => b.titles.length - a.titles.length);
  return (
    <section className="legends" aria-labelledby="legends-title">
      <header className="legends-head">
        <span className="eyebrow">ANTES DE POKEAPP</span>
        <h2 id="legends-title">Leyendas</h2>
        <p>
          Los campeones de nuestras partidas anteriores, con el equipo que los
          llevó a la gloria.
        </p>
      </header>
      <SpriteGeneration value={7}>
        <ol className="legends-list">
          {ranked.map((legend, index) => (
            <li
              key={legend.trainer}
              className="legend-showcase"
              aria-label={`${legend.trainer}, ${titles(legend.titles.length)}`}
            >
              <div className="legend-champion">
                <span className="legend-rank" aria-hidden="true">
                  {index + 1}
                </span>
                <div className="legend-portrait">
                  <TrainerPhoto name={legend.trainer} />
                  <span className="legend-medal" aria-hidden="true">
                    <Crown />
                  </span>
                </div>
                <div className="legend-champion-text">
                  <h3>{legend.trainer}</h3>
                  <span>{titles(legend.titles.length)}</span>
                  <span className="legend-trophies" aria-hidden="true">
                    {legend.titles.map((t) => (
                      <Trophy key={t.id} />
                    ))}
                  </span>
                </div>
              </div>
              <div className="legend-titles">
                {legend.titles.map((title) => (
                  <article
                    key={title.id}
                    className={`legend-card legend-${title.theme}`}
                    aria-label={`${legend.trainer}, ${
                      title.kind === "copa" ? "campeón de la" : "campeón de"
                    } ${title.series} ${title.game}`}
                  >
                    <span className="legend-kind">Campeón</span>
                    <h4 className="legend-game">
                      <small>{title.series}</small>
                      {title.game}
                    </h4>
                    <LegendTeam trainer={legend.trainer} team={title.team} />
                  </article>
                ))}
              </div>
            </li>
          ))}
        </ol>
        {doublesLegends.map((title) => (
          <article
            key={title.id}
            className={`legend-card legend-duo legend-${title.theme}`}
            aria-label={`${title.members.map((m) => m.trainer).join(" y ")}, campeones de la ${title.series} de ${title.game.toLowerCase()}`}
          >
            <header className="legend-duo-heading">
              <div>
                <span className="legend-kind">Campeones en pareja</span>
                <h3 className="legend-game">
                  <small>{title.series}</small>
                  {title.game}
                </h3>
              </div>
              <span className="legend-duo-trophy" aria-hidden="true">
                <Trophy />
              </span>
            </header>
            <div className="legend-duo-members">
              {title.members.map((member) => (
                <div className="legend-duo-member" key={member.trainer}>
                  <div className="legend-duo-champion">
                    <div className="legend-portrait">
                      <TrainerPhoto name={member.trainer} />
                      <span className="legend-medal" aria-hidden="true">
                        <Crown />
                      </span>
                    </div>
                    <div className="legend-champion-text">
                      <h4>{member.trainer}</h4>
                      <span>Campeón de dobles</span>
                    </div>
                  </div>
                  <LegendTeam trainer={member.trainer} team={member.team} />
                </div>
              ))}
            </div>
          </article>
        ))}
      </SpriteGeneration>
    </section>
  );
}
