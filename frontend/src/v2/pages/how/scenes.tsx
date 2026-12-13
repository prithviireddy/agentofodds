// The scene list: one entry per scene, in presenting order. Reading mode and presenting mode both render from it.
import type { Scene } from "./model";
import { TitleScene, ScatteredScene, CompareScene } from "./part1";
import { AgentsScene } from "./part2";
import ArchitectureScene from "./diagram";
import CompanyPath from "./companyPath";
import { AnalystScene, PortfolioScene, CriticScene } from "./part4";
import { RulesScene, SourcesScene, LimitsScene } from "./part5";
import { DemoScene } from "./part6";
import { ResultsScene, BuiltScene, QuestionsScene } from "./part7";

export const SCENES: Scene[] = [
  {
    id: "team",
    part: 1,
    title: "Agent of Odds",
    lead: "Multi-agent financial research and portfolio management",
    Component: TitleScene,
  },
  {
    id: "scattered",
    part: 1,
    title: "One stock, too much to read",
    steps: 4,
    Component: ScatteredScene,
  },
  {
    id: "compare",
    part: 1,
    title: "What existing systems miss",
    Component: CompareScene,
  },
  {
    id: "agents",
    part: 2,
    title: "Three agents, one decision",
    Component: AgentsScene,
  },
  { id: "system", part: 2, title: "The system", Component: ArchitectureScene },
  {
    id: "company",
    part: 3,
    title: "Follow one company",
    steps: 8,
    Component: CompanyPath,
  },
  {
    id: "analyst",
    part: 4,
    title: "Research Analyst",
    Component: AnalystScene,
  },
  {
    id: "portfolio",
    part: 4,
    title: "Portfolio & Risk Manager",
    Component: PortfolioScene,
  },
  {
    id: "critic",
    part: 4,
    title: "Critic & Reporter",
    Component: CriticScene,
  },
  {
    id: "rules",
    part: 5,
    title: "Try the rating rules",
    Component: RulesScene,
  },
  {
    id: "sources",
    part: 5,
    title: "Every claim has a source",
    Component: SourcesScene,
  },
  {
    id: "limits",
    part: 5,
    title: "What the AI does, and what it may not do",
    Component: LimitsScene,
  },
  { id: "demo", part: 6, title: "Start from zero", Component: DemoScene },
  {
    id: "results",
    part: 7,
    title: "What we measured",
    Component: ResultsScene,
  },
  {
    id: "built",
    part: 7,
    title: "What is built, and what is next",
    Component: BuiltScene,
  },
  { id: "questions", part: 7, title: "Questions", Component: QuestionsScene },
];
