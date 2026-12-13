import { Fragment, useState } from "react";
import { ApiError, deletePortfolio, renamePortfolio } from "../api";
import { ARROW, direction, money } from "../format";
import { Button, PageHeader, Notice, Region, StatusText } from "../ui";
import {
  PORTFOLIO_LIMIT,
  STATE_WORDS,
  deleteBlock,
  gainText,
  nameProblem,
  portfolioErrorText,
  portfolioState,
} from "../portfolioState";
import type { PortfolioSummary } from "../types";
import "../styles/portfolios.css";

export interface PortfoliosProps {
  portfolios: PortfolioSummary[] | null;
  portfolioId: string | null;
  refreshPortfolios: () => Promise<void>;
  onSignedOut: () => void;
}

interface RenameState {
  id: string;
  draft: string;
  problem: string | null;
  busy: boolean;
}

interface DeleteState {
  id: string;
  problem: string | null;
  busy: boolean;
}

const STATE_TONE: Record<string, "good" | "warn" | "neutral"> = {
  not_started: "neutral",
  running: "warn",
  waiting: "warn",
  approved: "good",
  not_approved: "neutral",
};

/**
 * /portfolios: every portfolio with its state, runs, value and gain, and Rename and Delete. Delete asks in the table
 * first and says that the records are kept but hidden. The last portfolio, or one with a run going, cannot be deleted.
 */
export default function Portfolios({
  portfolios,
  portfolioId,
  refreshPortfolios,
  onSignedOut,
}: PortfoliosProps) {
  const [rename, setRename] = useState<RenameState | null>(null);
  const [remove, setRemove] = useState<DeleteState | null>(null);
  const list = portfolios ?? [];
  const count = list.length;

  const startRename = (item: PortfolioSummary) => {
    setRemove(null);
    setRename({
      id: item.portfolio_id,
      draft: item.name,
      problem: null,
      busy: false,
    });
  };

  const saveRename = async (item: PortfolioSummary) => {
    if (!rename) return;
    const wrong = nameProblem(rename.draft);
    if (wrong) {
      setRename({ ...rename, problem: wrong });
      return;
    }
    const next = rename.draft.trim();
    if (next === item.name) {
      setRename(null);
      return;
    }
    setRename({ ...rename, busy: true, problem: null });
    try {
      await renamePortfolio(item.portfolio_id, next);
      setRename(null);
      await refreshPortfolios();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        onSignedOut();
        return;
      }
      setRename((prev) =>
        prev
          ? { ...prev, busy: false, problem: portfolioErrorText(failure) }
          : null,
      );
    }
  };

  const confirmDelete = async (item: PortfolioSummary) => {
    setRemove({ id: item.portfolio_id, problem: null, busy: true });
    try {
      await deletePortfolio(item.portfolio_id);
      setRemove(null);
      await refreshPortfolios();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        onSignedOut();
        return;
      }
      setRemove({
        id: item.portfolio_id,
        problem: portfolioErrorText(failure),
        busy: false,
      });
    }
  };

  return (
    <>
      <PageHeader
        title="Portfolios"
        lead="Each portfolio has its own companies, research runs, approvals and value. Deleting one keeps its records, but hides it."
        actions={
          <Button kind="primary" href="/portfolios/new">
            New portfolio
          </Button>
        }
      />
      <Region
        title="Your portfolios"
        note={
          portfolios === null
            ? "Loading…"
            : `${count} of ${PORTFOLIO_LIMIT} in use`
        }
        labelledBy="pm-title"
      >
        {portfolios === null ? (
          <p className="pf-muted" role="status">
            Loading your portfolios…
          </p>
        ) : (
          <table className="tbl pm-table">
            <caption className="sr-only">Your portfolios</caption>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Status</th>
                <th scope="col" className="num">
                  Runs
                </th>
                <th scope="col" className="num">
                  Value
                </th>
                <th scope="col" className="num">
                  Gain
                </th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.map((item) => {
                const state = portfolioState(item);
                const gain = gainText(item);
                const dir = direction(item.gain_pct);
                const blocked = deleteBlock(item, count);
                const editing = rename?.id === item.portfolio_id;
                const deleting = remove?.id === item.portfolio_id;
                const reasonId = `pm-reason-${item.portfolio_id}`;
                return (
                  <Fragment key={item.portfolio_id}>
                    <tr
                      aria-current={
                        item.portfolio_id === portfolioId ? "true" : undefined
                      }
                    >
                      <td>
                        <span className="pm-name">{item.name}</span>
                        {item.portfolio_id === portfolioId ? (
                          <span className="pf-item-tag">Current</span>
                        ) : null}
                      </td>
                      <td>
                        <StatusText tone={STATE_TONE[state] ?? "neutral"}>
                          {STATE_WORDS[state]}
                        </StatusText>
                      </td>
                      <td className="num">{item.run_count}</td>
                      <td className="num">
                        {item.has_book ? money(item.value) : "—"}
                      </td>
                      <td className="num">
                        {gain ? (
                          <span className={`pm-gain is-${dir}`}>
                            <span aria-hidden="true">{ARROW[dir]}</span> {gain}
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td>
                        <div className="pm-actions">
                          <button
                            type="button"
                            className="pm-action"
                            onClick={() => startRename(item)}
                            disabled={editing}
                          >
                            Rename
                          </button>
                          <button
                            type="button"
                            className="pm-action pm-action-danger"
                            disabled={blocked !== null || deleting}
                            aria-describedby={blocked ? reasonId : undefined}
                            onClick={() => {
                              setRename(null);
                              setRemove({
                                id: item.portfolio_id,
                                problem: null,
                                busy: false,
                              });
                            }}
                          >
                            Delete
                          </button>
                        </div>
                        {blocked ? (
                          <span id={reasonId} className="pm-reason">
                            {blocked}
                          </span>
                        ) : null}
                      </td>
                    </tr>
                    {editing && rename ? (
                      <tr className="pm-sub">
                        <td colSpan={6}>
                          <form
                            className="pm-rename"
                            onSubmit={(event) => {
                              event.preventDefault();
                              void saveRename(item);
                            }}
                            noValidate
                          >
                            <label
                              className="pf-field-label"
                              htmlFor={`pm-rename-${item.portfolio_id}`}
                            >
                              New name
                            </label>
                            <input
                              id={`pm-rename-${item.portfolio_id}`}
                              className="pf-input pm-input"
                              type="text"
                              autoComplete="off"
                              autoFocus
                              value={rename.draft}
                              aria-invalid={rename.problem ? true : undefined}
                              onChange={(event) =>
                                setRename({
                                  ...rename,
                                  draft: event.target.value,
                                  problem: null,
                                })
                              }
                            />
                            <Button
                              kind="primary"
                              type="submit"
                              disabled={rename.busy}
                            >
                              {rename.busy ? "Saving…" : "Save name"}
                            </Button>
                            <Button kind="link" onClick={() => setRename(null)}>
                              Cancel
                            </Button>
                            {rename.problem ? (
                              <Notice tone="error">{rename.problem}</Notice>
                            ) : null}
                          </form>
                        </td>
                      </tr>
                    ) : null}
                    {deleting && remove ? (
                      <tr className="pm-sub">
                        <td colSpan={6}>
                          <div className="pm-confirm">
                            <p>
                              Delete <strong>{item.name}</strong>? Its research
                              runs, approvals and value records are kept, but
                              the portfolio is hidden from Agent of Odds.
                            </p>
                            <div className="pm-confirm-actions">
                              <button
                                type="button"
                                className="btn btn-danger"
                                disabled={remove.busy}
                                onClick={() => void confirmDelete(item)}
                              >
                                {remove.busy ? "Deleting…" : "Delete portfolio"}
                              </button>
                              <Button
                                kind="link"
                                onClick={() => setRemove(null)}
                              >
                                Keep it
                              </Button>
                            </div>
                            {remove.problem ? (
                              <Notice tone="error">{remove.problem}</Notice>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        )}
      </Region>
    </>
  );
}
