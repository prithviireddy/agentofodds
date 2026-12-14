// The detail screens opened from the Questions slide, in menu order. REPLAY opens from the "now you decide" slide.
import type { Detail } from "../deck/contract";
import { CompanyDetail } from "./CompanyDetail";
import { CompareDetail } from "./CompareDetail";
import { InstructionsDetail } from "./InstructionsDetail";
import { ReplayDetail } from "./ReplayDetail";
import { RulesDetail } from "./RulesDetail";
import { SourcesDetail } from "./SourcesDetail";
import { SplitDetail } from "./SplitDetail";

export const DETAILS: Detail[] = [
  {
    id: "rules",
    label: "Try the rating rules",
    steps: 1,
    Component: RulesDetail,
  },
  {
    id: "company",
    label: "Follow one company",
    steps: 5,
    Component: CompanyDetail,
  },
  {
    id: "sources",
    label: "Sources behind a claim",
    steps: 1,
    Component: SourcesDetail,
  },
  {
    id: "instructions",
    label: "Instructions given to the AI",
    steps: 1,
    Component: InstructionsDetail,
  },
  {
    id: "compare",
    label: "Comparison with other systems",
    steps: 1,
    Component: CompareDetail,
  },
  {
    id: "split",
    label: "How money is split",
    steps: 2,
    Component: SplitDetail,
  },
];

export const REPLAY: Detail = {
  id: "replay",
  label: "Replay the recorded run",
  steps: 1,
  Component: ReplayDetail,
};
