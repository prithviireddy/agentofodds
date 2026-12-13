import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, createPortfolio } from "../api";
import { Button, Notice, PageHeader } from "../ui";
import {
  NAME_MAX,
  nameProblem,
  portfolioErrorText,
  suggestName,
} from "../portfolioState";
import type { PortfolioSummary } from "../types";
import "../styles/portfolios.css";

export interface NewPortfolioProps {
  portfolios: PortfolioSummary[] | null;
  onCreated: (portfolio: PortfolioSummary) => void;
  onSignedOut: () => void;
}

/**
 * /portfolios/new: a name field, focused, with a suggested name ("Panel demo", or the next free number). Creating a
 * portfolio chooses it and goes Home (App handles both through onCreated).
 */
export default function NewPortfolio({
  portfolios,
  onCreated,
  onSignedOut,
}: NewPortfolioProps) {
  const [name, setName] = useState(() =>
    suggestName((portfolios ?? []).map((item) => item.name)),
  );
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  // The suggested name is selected, so typing replaces it.
  useEffect(() => {
    inputRef.current?.focus();
    inputRef.current?.select();
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const wrong = nameProblem(name);
    if (wrong) {
      setProblem(wrong);
      inputRef.current?.focus();
      return;
    }
    setBusy(true);
    setProblem(null);
    try {
      const created = await createPortfolio(name.trim());
      onCreated(created);
    } catch (failure) {
      setBusy(false);
      if (failure instanceof ApiError && failure.status === 401) {
        onSignedOut();
        return;
      }
      setProblem(portfolioErrorText(failure));
      inputRef.current?.focus();
    }
  }

  return (
    <>
      <PageHeader
        title="New portfolio"
        lead="A portfolio starts empty. Its research runs, approvals and value stay separate from your other portfolios. The new one becomes your current portfolio."
      />
      <form className="pf-form" onSubmit={submit} noValidate>
        <label className="pf-field" htmlFor="pf-name">
          <span className="pf-field-label">Portfolio name</span>
          <input
            id="pf-name"
            ref={inputRef}
            className="pf-input"
            type="text"
            value={name}
            autoComplete="off"
            aria-describedby="pf-name-hint"
            aria-invalid={problem ? true : undefined}
            onChange={(event) => {
              setName(event.target.value);
              setProblem(null);
            }}
          />
          <span id="pf-name-hint" className="pf-hint">
            1 to {NAME_MAX} characters. Each name is used by one portfolio.
          </span>
        </label>
        {problem ? <Notice tone="error">{problem}</Notice> : null}
        <div className="pf-form-actions">
          <Button kind="primary" type="submit" disabled={busy}>
            {busy ? "Creating…" : "Create portfolio"}
          </Button>
          <Button kind="link" href="/">
            Back to Home
          </Button>
        </div>
      </form>
    </>
  );
}
