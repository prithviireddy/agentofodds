import type { ComponentType } from "react";

export interface DetailProps {
  step: number;
  setStep: (step: number) => void;
}

export interface Detail {
  id: string;
  label: string;
  steps: number;
  Component: ComponentType<DetailProps>;
}
