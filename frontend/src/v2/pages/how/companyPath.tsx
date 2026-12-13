// Scene 6, the centrepiece: one company followed through the eight steps of a recorded run. The path is a slim line
// on top; the stage below draws the data itself for the step, with one sentence and who does the work. Switching
// company keeps the step. Exxon Mobil stops at step 6 and its token stays there.
import { useState } from "react";
import { FEATURED, RECORDED_DATE, company, type Featured } from "./data";
import { CompanyPicker, Who } from "./shared";
import type { SceneProps, WhoKind } from "./model";
import { PathLine } from "./path/PathLine";
import {
  StageChoose,
  StageCollect,
  StageEvidence,
  StageJudge,
} from "./path/StageA";
import { StageRules, StageSize, StageCheck, StageDecide } from "./path/StageB";
import { useStageInstant } from "./path/Motion";
import { stepSentence } from "./path/stepText";
import "../../styles/how-path.css";

interface StepInfo {
  label: string;
  who: WhoKind[];
}

const STEPS: StepInfo[] = [
  { label: "You choose", who: ["you"] },
  { label: "Collect the data", who: ["data"] },
  { label: "Find the evidence", who: ["data"] },
  { label: "Judge four areas", who: ["ai", "python"] },
  { label: "Apply the rating rules", who: ["python"] },
  { label: "Filter and size", who: ["python"] },
  { label: "Check the work", who: ["ai", "python"] },
  { label: "You decide", who: ["you"] },
];

const STAGES = [
  StageChoose,
  StageCollect,
  StageEvidence,
  StageJudge,
  StageRules,
  StageSize,
  StageCheck,
  StageDecide,
] as const;

export default function CompanyPath({ step, presenting, onStep }: SceneProps) {
  const [symbol, setSymbol] = useState<Featured>(FEATURED[0]);
  // A mouse click leaves the button focused; arrow keys would then show its focus ring. Choosing releases it.
  const choose = (next: Featured) => {
    setSymbol(next);
    if (document.activeElement instanceof HTMLElement) {
      document.activeElement.blur();
    }
  };
  const item = company(symbol);
  // Companies with no weight stop at step 6 (index 5); the steps after that show the stop.
  const stopAt = item.weight > 0 ? STEPS.length - 1 : 5;
  const stopped = step > stopAt;
  const animate = !useStageInstant(step, presenting);
  const index = Math.min(Math.max(step, 0), STEPS.length - 1);
  const info: StepInfo = STEPS[index] ?? { label: "You choose", who: ["you"] };
  const Stage = STAGES[index] ?? StageChoose;
  return (
    <div className="how-company path-root">
      <div className="path-top">
        <CompanyPicker
          value={symbol}
          onChange={choose}
          label="Choose a company"
        />
        <span className="path-small">
          Recorded run, {RECORDED_DATE}. Switching company keeps the step.
        </span>
      </div>

      <PathLine
        labels={STEPS.map((stepInfo) => stepInfo.label)}
        step={index}
        stopAt={stopAt}
        symbol={item.symbol}
        stopped={stopped}
        stopNote={stopped ? `${item.name} stopped at step 6` : null}
        onStep={onStep}
      />

      <section
        className="path-card"
        aria-label={`Step ${index + 1}: ${info.label}`}
      >
        <header className="path-card-head">
          <p className="path-sentence">{stepSentence(index, item)}</p>
          <span className="how-who-row path-who">
            {info.who.map((kind) => (
              <Who key={kind} kind={kind} />
            ))}
          </span>
        </header>
        <div
          key={index}
          className={`path-stage${animate ? "" : " is-instant"}`}
        >
          <Stage item={item} symbol={item.symbol} animate={animate} />
        </div>
      </section>
    </div>
  );
}
